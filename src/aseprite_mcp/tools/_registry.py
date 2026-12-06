import functools
import inspect
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from .. import server
from ..errors import ToolError, describe_invalid
from ..ops import Op, output_file, run_ops
from ..paths import check_save_extension, resolve_path, same_file
from ..runner import lock_key

Builder = Callable[..., dict[str, Any]]
# Turns the op's raw result into the tool result; gets the result and the op params.
Finisher = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]

SpritePath = Annotated[
    str,
    # The server instructions say how relative paths resolve, once for every tool.
    Field(description="Sprite file"),
]

READ_ONLY = ToolAnnotations(readOnlyHint=True)

# Appended to tools that clients tend to call many times in a row; 50 small draws take
# about 750 ms as separate calls and 20 ms as one batch (with workers, Windows).
BATCH_HINT = "Many in a row? One `batch` call on the same file is much faster."

# tool name -> (op name, mutates, builder)
BATCHABLE: dict[str, tuple[str, bool, Builder]] = {}


@dataclass(frozen=True)
class _Extra:
    path_arg: str
    writes: str | None
    reads: str | None
    args_model: type[BaseModel]
    finish: Finisher | None


def _args_model(name: str, signature: inspect.Signature) -> type[BaseModel]:
    fields: dict[str, Any] = {}
    for param in signature.parameters.values():
        annotation = Any if param.annotation is param.empty else param.annotation
        default = ... if param.default is param.empty else param.default
        fields[param.name] = (annotation, default)
    # Tool parameters may share a name with a BaseModel method (move_region's `copy`);
    # the field wins on instances, which is all the batch validation needs.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore", message=r'Field name ".*" in ".*" shadows an attribute', category=UserWarning
        )
        return create_model(
            f"{name}_args",
            __config__=ConfigDict(extra="forbid", arbitrary_types_allowed=True),
            **fields,
        )


_EXTRA: dict[str, _Extra] = {}


def with_batch_hint(doc: str | None) -> str:
    """The docstring with BATCH_HINT as its last paragraph, indented like the rest."""
    lines = (doc or "").rstrip().splitlines()
    indents = [len(line) - len(line.lstrip()) for line in lines[1:] if line.strip()]
    indent = " " * min(indents, default=0)
    return "\n".join(lines) + f"\n\n{indent}{BATCH_HINT}\n{indent}"


def op_tool(
    op: str,
    *,
    mutates: bool,
    path_arg: str = "path",
    writes: str | None = None,
    reads: str | None = None,
    finish: Finisher | None = None,
    batch_hint: bool = False,
) -> Callable[[Builder], Callable[..., Any]]:
    """Register a tool that maps to exactly one Lua op.

    The decorated function receives the tool arguments except `path_arg` and returns
    the op params. The registered tool takes `path_arg` first, then the function's own
    parameters, so the schema comes from the function's signature and docstring.
    `writes` names a param holding an output path as the user gave it. The registry
    resolves it like any path, checks the folder, the extension and the builder's
    `overwrite` argument (False when it has none), and the op writes to a temporary
    file that replaces the output only when the whole run succeeds.
    `reads` names a param holding another existing sprite the op opens; it is resolved
    the same way, must differ from the sprite, and is locked for the run.
    `finish` reshapes the op's result in Python, in direct calls and in batch alike.
    `batch_hint` ends the tool description with BATCH_HINT; meant for mutating tools
    that are often called many times in a row.
    """

    def register(builder: Builder) -> Callable[..., Any]:
        name = builder.__name__
        if batch_hint and not mutates:
            raise TypeError(f"{name}: batch_hint is only for mutating tools")
        signature = inspect.signature(builder, eval_str=True)
        if path_arg in signature.parameters:
            raise TypeError(f"{name}: '{path_arg}' is added by op_tool, do not declare it")

        @functools.wraps(builder)
        async def tool(**kwargs: Any) -> dict[str, Any]:
            settings = server.get_settings()
            path = resolve_path(kwargs.pop(path_arg), settings, must_exist=True)
            built = make_op(name, builder(**kwargs), path, kwargs.get("overwrite", False))
            [result] = await run_ops(path, [built], settings=settings)
            return op_result(name, built, result)

        path_param = inspect.Parameter(
            path_arg, inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=SpritePath
        )
        if batch_hint:
            tool.__doc__ = with_batch_hint(builder.__doc__)
        tool.__signature__ = signature.replace(  # type: ignore[attr-defined]
            parameters=[path_param, *signature.parameters.values()],
            return_annotation=dict[str, Any],
        )
        read_only = not mutates and writes is None
        server.mcp.add_tool(tool, name=name, annotations=READ_ONLY if read_only else None)
        BATCHABLE[name] = (op, mutates, builder)
        _EXTRA[name] = _Extra(path_arg, writes, reads, _args_model(name, signature), finish)
        return tool

    return register


def _output_path(key: str, value: Any, overwrite: bool, sprite: Path) -> Path:
    final = resolve_path(str(value), server.get_settings(), must_exist=False)
    if same_file(final, sprite):
        raise ToolError(f"{key} must be a different file than the sprite itself")
    if final.is_dir():
        raise ToolError(f"{final} is a folder")
    if not final.parent.is_dir():
        raise ToolError(f"Folder does not exist: {final.parent}")
    check_save_extension(final)
    if final.exists() and not overwrite:
        raise ToolError(f"{final} already exists; pass overwrite=true to replace it")
    return final


def make_op(tool: str, params: dict[str, Any], path: Path, overwrite: bool = False) -> Op:
    op, mutates, _ = BATCHABLE[tool]
    params = dict(params)
    writes = []
    key = _EXTRA[tool].writes
    if key is not None:
        tmp, final = output_file(_output_path(key, params[key], overwrite, path))
        params[key] = str(tmp)
        writes.append((tmp, final))
    reads = []
    key = _EXTRA[tool].reads
    if key is not None:
        source = resolve_path(str(params[key]), server.get_settings(), must_exist=True)
        if same_file(source, path):
            raise ToolError(f"{key} must be a different file than the sprite itself")
        params[key] = str(source)
        reads.append(source)
    return Op(op, params, mutates, label=tool, writes=writes, reads=reads, overwrite=overwrite)


def op_result(tool: str, op: Op, result: dict[str, Any]) -> dict[str, Any]:
    extra = _EXTRA[tool]
    if extra.finish is not None:
        result = extra.finish(result, op.params)
    key = extra.writes
    if key is None:
        return result
    return {**result, key: str(op.writes[0][1])}


def _is_batch_file(value: Any, path: Path) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return same_file(resolve_path(value, server.get_settings(), must_exist=False), path)
    except ToolError:
        return False


def batch_op(index: int, tool: str, args: dict[str, Any], path: Path) -> Op:
    """Build the op for one batch entry, validating `args` like a direct call."""
    if tool not in BATCHABLE:
        allowed = ", ".join(sorted(BATCHABLE))
        raise ToolError(f"op {index}: {tool!r} cannot be used in batch; batchable tools: {allowed}")
    path_arg = _EXTRA[tool].path_arg
    if path_arg in args:
        # Repeating the batch's own file is harmless and common; anything else is refused.
        if not _is_batch_file(args[path_arg], path):
            raise ToolError(
                f"op {index} ({tool}): '{path_arg}' names another file; every op in a batch "
                f"works on the batch path, so remove '{path_arg}' from args"
            )
        args = {key: value for key, value in args.items() if key != path_arg}
    builder = BATCHABLE[tool][2]
    try:
        model = _EXTRA[tool].args_model.model_validate(args)
        valid = {name: getattr(model, name) for name in type(model).model_fields}
        return make_op(tool, builder(**valid), path, valid.get("overwrite", False))
    except ValidationError as e:
        raise ToolError(f"op {index} ({tool}): invalid arguments: {describe_invalid(e)}") from None
    except (ToolError, ValueError) as e:
        raise ToolError(f"op {index} ({tool}): {e}") from None


async def run_batch(path: Path, entries: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    built = [batch_op(i, tool, args, path) for i, (tool, args) in enumerate(entries, 1)]
    seen: dict[str, int] = {}
    for i, op in enumerate(built, 1):
        for _, final in op.writes:
            key = lock_key(final)
            if key in seen:
                first = seen[key]
                raise ToolError(
                    f"op {first} ({entries[first - 1][0]}) and op {i} ({entries[i - 1][0]}) "
                    f"both write {final}"
                )
            seen[key] = i
    results = await run_ops(path, built, settings=server.get_settings())
    return [op_result(tool, op, r) for (tool, _), op, r in zip(entries, built, results)]
