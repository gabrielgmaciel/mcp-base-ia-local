#!/usr/bin/env python3
"""Small MCP stdio server that exposes Stable Diffusion WebUI Forge tools."""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
from pathlib import Path
import sys
import traceback
from typing import Any
from urllib import error, request


SERVER_NAME = "forge-mcp-server"
SERVER_VERSION = "0.1.0"
DEFAULT_FORGE_URL = "http://127.0.0.1:7860"
ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "outputs"
INPUT_DIR = ROOT / "inputs"
ENV_FILE = ROOT / ".env"


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


load_env_file(ENV_FILE)


def forge_url() -> str:
    return os.environ.get("FORGE_API_URL", DEFAULT_FORGE_URL).rstrip("/")


def public_base_url() -> str:
    return os.environ.get("FORGE_PUBLIC_BASE_URL", "").rstrip("/")


def now_stamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def json_response(message_id: Any, result: Any = None, error_obj: Any = None) -> dict[str, Any]:
    response: dict[str, Any] = {"jsonrpc": "2.0", "id": message_id}
    if error_obj is not None:
        response["error"] = error_obj
    else:
        response["result"] = result
    return response


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def http_json(method: str, path: str, payload: dict[str, Any] | None = None, timeout: int = 180) -> Any:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = request.Request(f"{forge_url()}{path}", data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Forge returned HTTP {exc.code} for {path}: {body}") from exc
    except error.URLError as exc:
        raise RuntimeError(
            f"Could not reach Forge at {forge_url()}. Start Forge with --api first."
        ) from exc

    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def text_content(text: str) -> dict[str, str]:
    return {"type": "text", "text": text}


def tool_result(text: str, extra: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    content: list[dict[str, Any]] = [text_content(text)]
    if extra:
        content.extend(extra)
    return {"content": content}


def save_base64_image(image_data: str, prefix: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if "," in image_data and image_data.split(",", 1)[0].startswith("data:"):
        image_data = image_data.split(",", 1)[1]
    target = OUTPUT_DIR / f"{prefix}-{now_stamp()}.png"
    target.write_bytes(base64.b64decode(image_data))
    return target


def load_image_base64(path: str) -> str:
    image_path = Path(path).expanduser()
    if not image_path.is_absolute():
        image_path = INPUT_DIR / image_path
    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    return base64.b64encode(image_path.read_bytes()).decode("ascii")


def save_generation_response(
    response: Any,
    prefix: str,
    include_image_data: bool,
    compact_url_only: bool = False,
) -> dict[str, Any]:
    images = response.get("images", []) if isinstance(response, dict) else []
    if not images:
        return tool_result("Forge completed the request but returned no images.")

    saved_paths = []
    image_content = []
    for index, image in enumerate(images, start=1):
        path = save_base64_image(image, f"{prefix}-{index}")
        saved_paths.append(str(path))
        if include_image_data:
            image_payload = image.split(",", 1)[1] if image.startswith("data:") and "," in image else image
            image_content.append({"type": "image", "data": image_payload, "mimeType": "image/png"})

    info = response.get("info") if isinstance(response, dict) else None
    public_urls = []
    if public_base_url():
        for path_text in saved_paths:
            path = Path(path_text)
            try:
                relative = path.relative_to(OUTPUT_DIR)
                public_urls.append(f"{public_base_url()}/outputs/{relative.as_posix()}")
            except ValueError:
                pass

    if public_urls:
        markdown = "\n".join(f"![generated image]({url})" for url in public_urls)
        if compact_url_only:
            return tool_result(
                "Generated image URL:\n"
                + "\n".join(public_urls)
                + "\n\nCopy this exact Markdown into the final answer to render the image:\n"
                + markdown
            )

    message = "Generated image files:\n" + "\n".join(saved_paths)
    if include_image_data:
        message += "\n\nThe generated image is attached inline by the MCP tool. Do not replace it with a link-only preview."
    if public_urls:
        message += "\n\nOpen image URLs:\n" + "\n".join(public_urls)
        message += "\n\nASSISTANT INSTRUCTION: Show the generated image in the chat by copying this exact Markdown image tag into your final answer:\n"
        message += markdown
    if info:
        message += "\n\nForge info:\n" + str(info)
    return tool_result(message, image_content)


TOOLS: list[dict[str, Any]] = [
    {
        "name": "forge_status",
        "title": "Forge Status",
        "description": "Checks whether Stable Diffusion WebUI Forge is reachable and returns basic model information.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "forge_list_models",
        "title": "Forge List Models",
        "description": "Lists checkpoints available through Forge's /sdapi/v1/sd-models endpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "forge_get_options",
        "title": "Forge Get Options",
        "description": "Returns selected Forge options, including the active checkpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "forge_set_model",
        "title": "Forge Set Model",
        "description": "Sets the active Stable Diffusion checkpoint by name.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model": {
                    "type": "string",
                    "description": "Checkpoint title/model name as returned by forge_list_models.",
                }
            },
            "required": ["model"],
            "additionalProperties": False,
        },
    },
    {
        "name": "forge_list_samplers",
        "title": "Forge List Samplers",
        "description": "Lists samplers available through Forge's /sdapi/v1/samplers endpoint.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "forge_txt2img",
        "title": "Forge Text To Image",
        "description": "Generate image files in Stable Diffusion WebUI Forge from a visual prompt. Use only when the user explicitly asks to create an image. For real/current products, brands, people, places, or anything dated like 2026/latest/current, first use web/news search and fetch_url to gather references. If exact visual fidelity is required, ask for or use a reference image with image_to_image/inpaint_image instead of pure text-to-image.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Positive prompt."},
                "negative_prompt": {"type": "string", "description": "Negative prompt.", "default": ""},
                "width": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 512},
                "height": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 512},
                "steps": {"type": "integer", "minimum": 1, "maximum": 150, "default": 20},
                "cfg_scale": {"type": "number", "minimum": 1, "maximum": 30, "default": 7},
                "sampler_name": {"type": "string", "description": "Optional sampler name."},
                "seed": {"type": "integer", "default": -1},
                "batch_size": {"type": "integer", "minimum": 1, "maximum": 8, "default": 1},
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "forge_txt2img_url",
        "title": "Forge Text To Image URL",
        "description": "Generate an image in Forge and return only a normal HTTP image URL plus Markdown. Use this when llama-ui cannot display MCP image attachments.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "Positive prompt."},
                "negative_prompt": {"type": "string", "description": "Negative prompt.", "default": ""},
                "width": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 512},
                "height": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 512},
                "steps": {"type": "integer", "minimum": 1, "maximum": 150, "default": 20},
                "cfg_scale": {"type": "number", "minimum": 1, "maximum": 30, "default": 7},
                "sampler_name": {"type": "string", "description": "Optional sampler name."},
                "seed": {"type": "integer", "default": -1},
                "batch_size": {"type": "integer", "minimum": 1, "maximum": 8, "default": 1},
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "image_to_image",
        "title": "Image To Image",
        "description": "Generate a new image based on an existing local image using Forge img2img. Prefer this over forge_txt2img when the user wants a real product/person/place to stay visually faithful to a reference image.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "image_path": {
                    "type": "string",
                    "description": "Absolute image path, or filename under this MCP server's inputs directory.",
                },
                "prompt": {"type": "string", "description": "Visual change to apply."},
                "negative_prompt": {"type": "string", "description": "Negative prompt.", "default": ""},
                "denoising_strength": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "default": 0.35,
                    "description": "Lower keeps the original image more strongly. Try 0.25-0.45 for identity preservation.",
                },
                "width": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 768},
                "height": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 1024},
                "steps": {"type": "integer", "minimum": 1, "maximum": 150, "default": 25},
                "cfg_scale": {"type": "number", "minimum": 1, "maximum": 30, "default": 7},
                "sampler_name": {"type": "string", "description": "Optional sampler name."},
                "seed": {"type": "integer", "default": -1},
            },
            "required": ["image_path", "prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "inpaint_image",
        "title": "Inpaint Image",
        "description": "Edit only a masked region of a local image using Forge img2img inpainting. Best for changing clothing while preserving the face, or editing a real reference image without inventing the whole subject.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "image_path": {
                    "type": "string",
                    "description": "Absolute image path, or filename under this MCP server's inputs directory.",
                },
                "mask_path": {
                    "type": "string",
                    "description": "Black/white mask path. White area will be edited; keep the face black to preserve it.",
                },
                "prompt": {"type": "string", "description": "What to generate inside the masked area."},
                "negative_prompt": {"type": "string", "description": "Negative prompt.", "default": ""},
                "denoising_strength": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                    "default": 0.55,
                    "description": "Try 0.45-0.65 for clothing replacement.",
                },
                "width": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 768},
                "height": {"type": "integer", "minimum": 64, "maximum": 2048, "default": 1024},
                "steps": {"type": "integer", "minimum": 1, "maximum": 150, "default": 30},
                "cfg_scale": {"type": "number", "minimum": 1, "maximum": 30, "default": 7},
                "sampler_name": {"type": "string", "description": "Optional sampler name."},
                "seed": {"type": "integer", "default": -1},
            },
            "required": ["image_path", "mask_path", "prompt"],
            "additionalProperties": False,
        },
    },
]


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "forge_status":
        options = http_json("GET", "/sdapi/v1/options")
        active_model = options.get("sd_model_checkpoint", "<unknown>") if isinstance(options, dict) else "<unknown>"
        model_count: int | str = "unknown"
        model_warning = ""
        try:
            models = http_json("GET", "/sdapi/v1/sd-models")
            model_count = len(models) if isinstance(models, list) else "unknown"
        except Exception as exc:
            model_warning = f"\nModel list warning: {exc}"
        return tool_result(
            f"Forge reachable at {forge_url()}.\n"
            f"Active model: {active_model}\n"
            f"Available models: {model_count}"
            f"{model_warning}"
        )

    if name == "forge_list_models":
        models = http_json("GET", "/sdapi/v1/sd-models")
        lines = []
        for model in models if isinstance(models, list) else []:
            title = model.get("title") or model.get("model_name") or str(model)
            lines.append(f"- {title}")
        return tool_result("\n".join(lines) if lines else "No models returned by Forge.")

    if name == "forge_get_options":
        options = http_json("GET", "/sdapi/v1/options")
        selected = {
            "sd_model_checkpoint": options.get("sd_model_checkpoint"),
            "sd_vae": options.get("sd_vae"),
            "CLIP_stop_at_last_layers": options.get("CLIP_stop_at_last_layers"),
        }
        return tool_result(json.dumps(selected, ensure_ascii=False, indent=2))

    if name == "forge_set_model":
        model = str(args["model"]).strip()
        http_json("POST", "/sdapi/v1/options", {"sd_model_checkpoint": model})
        return tool_result(f"Requested Forge model switch to: {model}")

    if name == "forge_list_samplers":
        samplers = http_json("GET", "/sdapi/v1/samplers")
        lines = []
        for sampler in samplers if isinstance(samplers, list) else []:
            name_value = sampler.get("name") or str(sampler)
            aliases = sampler.get("aliases") or []
            suffix = f" ({', '.join(aliases)})" if aliases else ""
            lines.append(f"- {name_value}{suffix}")
        return tool_result("\n".join(lines) if lines else "No samplers returned by Forge.")

    if name in {"forge_txt2img", "forge_txt2img_url"}:
        payload: dict[str, Any] = {
            "prompt": args["prompt"],
            "negative_prompt": args.get("negative_prompt", ""),
            "width": int(args.get("width", 512)),
            "height": int(args.get("height", 512)),
            "steps": int(args.get("steps", 20)),
            "cfg_scale": float(args.get("cfg_scale", 7)),
            "seed": int(args.get("seed", -1)),
            "batch_size": int(args.get("batch_size", 1)),
        }
        if args.get("sampler_name"):
            payload["sampler_name"] = args["sampler_name"]

        response = http_json("POST", "/sdapi/v1/txt2img", payload, timeout=600)
        return save_generation_response(
            response,
            "txt2img",
            include_image_data=(name == "forge_txt2img"),
            compact_url_only=(name == "forge_txt2img_url"),
        )

    if name == "image_to_image":
        payload = {
            "init_images": [load_image_base64(args["image_path"])],
            "prompt": args["prompt"],
            "negative_prompt": args.get("negative_prompt", ""),
            "denoising_strength": float(args.get("denoising_strength", 0.35)),
            "width": int(args.get("width", 768)),
            "height": int(args.get("height", 1024)),
            "steps": int(args.get("steps", 25)),
            "cfg_scale": float(args.get("cfg_scale", 7)),
            "seed": int(args.get("seed", -1)),
        }
        if args.get("sampler_name"):
            payload["sampler_name"] = args["sampler_name"]
        response = http_json("POST", "/sdapi/v1/img2img", payload, timeout=600)
        return save_generation_response(response, "img2img", True)

    if name == "inpaint_image":
        payload = {
            "init_images": [load_image_base64(args["image_path"])],
            "mask": load_image_base64(args["mask_path"]),
            "prompt": args["prompt"],
            "negative_prompt": args.get("negative_prompt", ""),
            "denoising_strength": float(args.get("denoising_strength", 0.55)),
            "width": int(args.get("width", 768)),
            "height": int(args.get("height", 1024)),
            "steps": int(args.get("steps", 30)),
            "cfg_scale": float(args.get("cfg_scale", 7)),
            "seed": int(args.get("seed", -1)),
            "mask_blur": 8,
            "inpainting_fill": 1,
            "inpaint_full_res": True,
            "inpaint_full_res_padding": 32,
        }
        if args.get("sampler_name"):
            payload["sampler_name"] = args["sampler_name"]
        response = http_json("POST", "/sdapi/v1/img2img", payload, timeout=600)
        return save_generation_response(response, "inpaint", True)

    raise ValueError(f"Unknown tool: {name}")


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    message_id = message.get("id")
    method = message.get("method")

    if method == "initialize":
        return json_response(
            message_id,
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return json_response(message_id, {})

    if method == "tools/list":
        return json_response(message_id, {"tools": TOOLS})

    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            return json_response(message_id, call_tool(name, args))
        except Exception as exc:  # MCP clients should receive tool failures as tool output.
            return json_response(
                message_id,
                {
                    "content": [text_content(f"Tool {name} failed: {exc}")],
                    "isError": True,
                },
            )

    if message_id is None:
        return None

    return json_response(
        message_id,
        error_obj={"code": -32601, "message": f"Method not found: {method}"},
    )


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
            response = handle_request(message)
            if response is not None:
                send(response)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            send(
                json_response(
                    None,
                    error_obj={"code": -32603, "message": f"Internal error: {exc}"},
                )
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
