# 바닥·벽 색 그림 1장 → 재질 맵 한 벌 (노멀·거칠기·그늘·높이), 엔진별 규격으로 정리 — Comfy Tatami
# 같은 폴더 작업법.md 를 먼저 읽는다 (설치·모델·한계).
#
# 사용 (파이썬 = {ComfyRoot}\python_embeded\python.exe -I):
#   python pbr_maps.py seam <그림.png>                                  # 이 그림이 이어 붙여지는지만 잰다 (서버 필요 없음)
#   python pbr_maps.py check [--server http://127.0.0.1:8188]           # 필요한 노드·모델이 서버에 있는지만 본다 (실행 0)
#   python pbr_maps.py make <그림.png> <이름> <저장 폴더> [--engine godot|unity|unreal] [--normal 2.0] [--server ...]
#   python pbr_maps.py pack <맵 5장이 든 폴더> <이름> <저장 폴더> [--engine ...] [--normal 2.0]   # 이미 뽑은 맵을 규격만 다시
#
# 표준 라이브러리 + numpy + Pillow 만 쓴다 (둘 다 ComfyUI 파이썬에 들어 있음). 서버와는 HTTP 로만 말한다.
import json, sys, os, io, glob, time, uuid, argparse, urllib.request, urllib.parse, urllib.error
import numpy as np
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")

TEMPLATE = "image_tatami_i2mat.json"
NEED_NODES = ["SeamlessTiling", "SeamlessTilingVAE", "MarigoldV2PostProcess", "ConditioningLoader", "SaveImageAdvanced"]
NEED_FILES = {
    "UNETLoader": ("unet_name", ["qwen_image_edit_2509_int8_convrot.safetensors"]),
    "LoraLoaderModelOnly": ("lora_name", [f"comfy_tatami_{m}.safetensors" for m in ("basecolor", "normal", "height", "roughness", "ao")]),
    "VAELoader": ("vae_name", [f"marigold_v2_{m}_vae.safetensors" for m in ("albedo", "depth_log_stage2", "normals")]),
    "ConditioningLoader": ("conditioning_name", [f"marigold_v2_{m}_conditioning.safetensors" for m in ("albedo", "depth", "normals")]),
}
MAPS = ("basecolor", "normal", "height", "roughness", "ao")
SEAM_LIMIT = 1.5
WIDGET_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
SKIP_NODES = {"Note", "MarkdownNote", "Reroute", "PrimitiveNode"}


def http_json(server, path, body=None):
    request = urllib.request.Request(server + path, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(request, timeout=120))
    except urllib.error.HTTPError as error:
        raise SystemExit(f"서버가 거절함 {path}: {error.read().decode('utf-8', 'replace')[:800]}")
    except urllib.error.URLError:
        raise SystemExit(f"ComfyUI 서버에 못 닿음: {server} — 그림 도구를 먼저 켠다")


def seam_ratio(image):
    pixels = np.asarray(image.convert("RGB")).astype(np.float64) / 255
    across = np.abs(pixels[:, 0] - pixels[:, -1]).mean() / max(np.abs(np.diff(pixels, axis=1)).mean(), 1e-9)
    down = np.abs(pixels[0] - pixels[-1]).mean() / max(np.abs(np.diff(pixels, axis=0)).mean(), 1e-9)
    return round(float(across), 2), round(float(down), 2)


def seam_verdict(image):
    across, down = seam_ratio(image)
    tiles = max(across, down) <= SEAM_LIMIT
    return tiles, f"이음새 비 가로 {across} · 세로 {down} (1 안팎 = 이어짐, {SEAM_LIMIT} 넘으면 경계선이 보임)"


def choices(info, node, field):
    spec = info.get(node, {}).get("input", {}).get("required", {}).get(field)
    if not spec:
        return []
    if isinstance(spec[0], list):
        return spec[0]
    return (spec[1] or {}).get("options", []) if len(spec) > 1 else []


def check(server):
    info = http_json(server, "/object_info")
    missing = [f"노드 {n}" for n in NEED_NODES if n not in info]
    for node, (field, files) in NEED_FILES.items():
        have = choices(info, node, field)
        missing += [f"모델 {f}" for f in files if f not in have]
    if missing:
        print("빠진 것:\n  " + "\n  ".join(missing))
        print("노드가 빠졌으면 ComfyUI 0.49 이상으로, 모델이 빠졌으면 작업법 2절대로 받는다.")
        return False
    print("준비됨")
    return True


def ui_to_api(ui, info):
    links = {link[0]: [str(link[1]), link[2]] for link in ui["links"]}
    api = {}
    for node in ui["nodes"]:
        kind = node["type"]
        if kind in SKIP_NODES or node.get("mode", 0) in (2, 4):
            continue
        if kind not in info:
            raise SystemExit(f"서버에 없는 노드: {kind} — ComfyUI 가 0.49 보다 옛 판 (작업법 2절)")
        spec = info[kind]["input"]
        ordered = list(spec.get("required", {}).items()) + list(spec.get("optional", {}).items())
        linked = {i["name"]: links[i["link"]] for i in node.get("inputs", []) or [] if i.get("link") is not None}
        values = list(node.get("widgets_values") or [])
        inputs = {}
        for name, field in ordered:
            kind_of_field = field[0]
            options = field[1] if len(field) > 1 and isinstance(field[1], dict) else {}
            if isinstance(kind_of_field, str) and kind_of_field.startswith("COMFY_DYNAMICCOMBO"):
                key = values.pop(0)
                inputs[name] = key
                chosen = next(o for o in options["options"] if o["key"] == key)
                for sub in list(chosen["inputs"].get("required", {})) + list(chosen["inputs"].get("optional", {})):
                    if values:
                        inputs[f"{name}.{sub}"] = values.pop(0)
            elif isinstance(kind_of_field, list) or kind_of_field in WIDGET_TYPES:
                value = values.pop(0) if values else None
                if options.get("control_after_generate") and values:
                    values.pop(0)
                if options.get("image_upload") and values and values[0] == "image":
                    values.pop(0)
                if name in linked:
                    inputs[name] = linked[name]
                elif value is not None:
                    inputs[name] = value
            elif name in linked:
                inputs[name] = linked[name]
        api[str(node["id"])] = {"class_type": kind, "inputs": inputs}
    return api


def upload(server, path):
    boundary = uuid.uuid4().hex
    name = f"pbr_{uuid.uuid4().hex[:8]}.png"
    buffer = io.BytesIO()
    Image.open(path).convert("RGB").save(buffer, "PNG")
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\nContent-Type: image/png\r\n\r\n").encode() + buffer.getvalue() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(server + "/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
    return json.load(urllib.request.urlopen(request, timeout=120))["name"]


def generate(server, image_path, work_dir):
    info = http_json(server, "/object_info")
    try:
        ui = json.load(urllib.request.urlopen(f"{server}/templates/{TEMPLATE}", timeout=60))
    except urllib.error.HTTPError:
        raise SystemExit(f"템플릿 없음: {TEMPLATE} — ComfyUI 0.49 이상이어야 한다 (작업법 2절)")
    api = ui_to_api(ui, info)
    uploaded = upload(server, image_path)
    tag = "pbr_" + uuid.uuid4().hex[:8]
    for node in api.values():
        if node["class_type"] == "LoadImage":
            node["inputs"]["image"] = uploaded
        if node["class_type"].startswith("SaveImage"):
            node["inputs"]["filename_prefix"] = f"{tag}/{str(node['inputs'].get('filename_prefix', 'map')).split('/')[-1]}"
    started = time.time()
    prompt_id = http_json(server, "/prompt", {"prompt": api})["prompt_id"]
    while True:
        history = http_json(server, "/history/" + prompt_id)
        status = history.get(prompt_id, {}).get("status", {})
        if status.get("completed") is not None:
            break
        time.sleep(3)
    if status.get("status_str") != "success":
        raise SystemExit("ComfyUI 실행 실패: " + json.dumps(status.get("messages"), ensure_ascii=False)[:1500])
    os.makedirs(work_dir, exist_ok=True)
    for output in history[prompt_id]["outputs"].values():
        for item in output.get("images", []):
            query = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item["subfolder"], "type": item["type"]})
            with open(os.path.join(work_dir, item["filename"]), "wb") as f:
                f.write(urllib.request.urlopen(f"{server}/view?{query}", timeout=120).read())
    print(f"맵 5장 생성 {round(time.time() - started)}초")


def find_maps(folder):
    found = {}
    for name in MAPS:
        hits = sorted(glob.glob(os.path.join(folder, f"*{name}*.png")))
        if not hits:
            raise SystemExit(f"{folder} 에 {name} 맵이 없음")
        found[name] = hits[-1]
    return found


def gray8(path):
    pixels = np.asarray(Image.open(path)).astype(np.float64)
    if pixels.ndim == 3:
        pixels = pixels[..., 0]
    return np.clip(pixels / (257.0 if pixels.max() > 255 else 1.0), 0, 255).round().astype(np.uint8)


def shape_normal(path, strength, flip_green):
    vectors = np.asarray(Image.open(path).convert("RGB")).astype(np.float64) / 255 * 2 - 1
    vectors[..., :2] *= strength
    vectors /= np.linalg.norm(vectors, axis=2, keepdims=True)
    if flip_green:
        vectors[..., 1] = -vectors[..., 1]
    return Image.fromarray(((vectors * 0.5 + 0.5) * 255).round().astype(np.uint8))


def pack(source, name, out_dir, engine, strength):
    maps = find_maps(source)
    os.makedirs(out_dir, exist_ok=True)
    base = Image.open(maps["basecolor"]).convert("RGB")
    rough, ao = gray8(maps["roughness"]), gray8(maps["ao"])
    zero = np.zeros_like(rough)
    written = {}

    def save(suffix, image):
        path = os.path.join(out_dir, f"{name}_{suffix}.png")
        image.save(path)
        written[suffix] = path

    save("albedo", base)
    save("normal", shape_normal(maps["normal"], strength, flip_green=(engine == "unreal")))
    save("height", Image.open(maps["height"]))
    if engine == "unity":
        save("metallic_smoothness", Image.fromarray(np.dstack([zero, zero, zero, 255 - rough]), "RGBA"))
        save("ao", Image.fromarray(ao))
    else:
        save("orm", Image.fromarray(np.dstack([ao, rough, zero])))
    tiles, text = seam_verdict(base)
    print(f"결과 {engine}: " + ", ".join(os.path.basename(p) for p in written.values()))
    print("결과 베이스 " + text)
    if not tiles:
        print("⚠ 결과가 이어 붙여지지 않는다 — 입력 그림부터 이어지는 것으로 바꾼다 (작업법 3절)")
    return written


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["seam", "check", "make", "pack"])
    parser.add_argument("args", nargs="*")
    parser.add_argument("--server", default="http://127.0.0.1:8188")
    parser.add_argument("--engine", default="godot", choices=["godot", "unity", "unreal"])
    parser.add_argument("--normal", type=float, default=2.0)
    options = parser.parse_args()
    if options.command == "seam":
        tiles, text = seam_verdict(Image.open(options.args[0]))
        print(("이어짐 — " if tiles else "안 이어짐 — ") + text)
        sys.exit(0 if tiles else 1)
    if options.command == "check":
        sys.exit(0 if check(options.server) else 1)
    if options.command == "pack":
        source, name, out_dir = options.args
        pack(source, name, out_dir, options.engine, options.normal)
        return
    image_path, name, out_dir = options.args
    tiles, text = seam_verdict(Image.open(image_path))
    print("입력 " + text)
    if not tiles:
        print("⚠ 입력이 이어 붙여지지 않는다 — 맵은 나오지만 깔면 경계선이 보인다 (작업법 3절)")
    if not check(options.server):
        sys.exit(1)
    work_dir = os.path.join(out_dir, "_원본맵")
    generate(options.server, image_path, work_dir)
    pack(work_dir, name, out_dir, options.engine, options.normal)


main()
