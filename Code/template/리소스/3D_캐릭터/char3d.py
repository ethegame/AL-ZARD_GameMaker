# 그림 1장 → 게임용 3D 캐릭터(.glb): TRELLIS.2 메시 → LATO.2 저폴리 → 텍스처 다시 굽기 → SkinTokens 뼈·웨이트 → 뼈 이름 정리
# 같은 폴더 작업법.md 를 먼저 읽는다 (설치·모델·라이선스·한계).
#
# 사용 (ComfyUI 서버가 켜져 있어야 함, 파이썬 = {ComfyRoot}\python_embeded\python.exe -I):
#   python char3d.py make <그림.png> <이름> <저장 폴더> [--server http://127.0.0.1:8188] [--verts 2500] [--tex 1024] [--up 1536] [--no-rig]
#   python char3d.py rename <리깅된.glb> <결과.glb>      # 뼈 이름만 다시 붙이기
#   python char3d.py check [--server ...]               # 필요한 노드·모델이 서버에 있는지만 본다 (실행 0)
#
# 표준 라이브러리 + numpy 만 쓴다. 서버와는 HTTP 로만 말한다(입력은 /upload/image, 결과는 /view 로 받음).
import json, sys, time, uuid, struct, argparse, urllib.request, urllib.parse, urllib.error
sys.stdout.reconfigure(encoding="utf-8")

TEMPLATE = "3d_pixal3d_trellis2_image_to_model.json"   # ComfyUI 내장 템플릿 (0.46 에서 확인)
NEED_MODELS = {   # 이 경로에서 실제로 쓰는 모델만 (Pixal3D 가지는 잘라 냄)
    "UNETLoader": ("unet_name", "trellis_2_int8_convrot.safetensors"),
    "CLIPVisionLoader": ("clip_name", "dino_v3_L_naf_fp32.safetensors"),
    "LoadBackgroundRemovalModel": ("bg_removal_name", "birefnet.safetensors"),
}
NEED_VAES = ["trellis_2_shape_vae_bf16.safetensors", "trellis_2_texture_vae_bf16.safetensors"]
NEED_NODES = ["Trellis2ShapeStage", "LATO2Remesh", "SkinTokensRig", "SkinTokensLoader", "Save3DAdvanced"]


def get(server, path):
    return urllib.request.urlopen(server + path, timeout=60)


# ---------- UI 워크플로 → API 프롬프트 ----------
WIDGET_PRIMS = {"INT", "FLOAT", "STRING", "BOOLEAN", "BOOL", "COMBO", "COLOR", "LOAD_3D"}
SKIP = {"Note", "MarkdownNote", "Reroute", "PrimitiveNode"}


def ui_to_api(ui, info):
    links = {l[0]: l for l in ui["links"]}
    api = {}

    def is_widget(spec):
        t = spec[0]
        if isinstance(t, list) or t in WIDGET_PRIMS:
            return True
        opts = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
        return bool(opts.get("widgetType")) or t.startswith("COMFY_DYNAMICCOMBO")

    for n in ui["nodes"]:
        t = n["type"]
        if t in SKIP or n.get("mode", 0) in (2, 4):
            continue
        if t not in info:
            raise SystemExit(f"서버에 없는 노드: {t} — ComfyUI 가 너무 옛 판이거나 커스텀 노드가 빠짐 (작업법 2절)")
        d = info[t]
        req, opt = d["input"].get("required", {}), d["input"].get("optional", {})
        order = d.get("input_order", {})
        names = order.get("required", list(req)) + order.get("optional", list(opt))
        specs = {**req, **opt}
        linked = {}
        for inp in n.get("inputs", []) or []:
            if inp.get("link") is not None:
                l = links[inp["link"]]
                linked[inp["name"]] = [str(l[1]), l[2]]
        vals = list(n.get("widgets_values") or []) if isinstance(n.get("widgets_values"), list) else []
        inputs, vi = {}, 0
        for name in names:
            spec = specs[name]
            if is_widget(spec) and vi < len(vals):
                v = vals[vi]; vi += 1
                opts = spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {}
                # 시드 뒤의 'fixed/randomize' 값은 위젯이 아니라 UI 설정 → 건너뜀
                if (opts.get("control_after_generate") or name in ("seed", "noise_seed")) and vi < len(vals) \
                        and vals[vi] in ("fixed", "randomize", "increment", "decrement"):
                    vi += 1
                if name not in linked:
                    inputs[name] = v
                # 동적 콤보: 고른 키의 하위 입력이 바로 뒤 위젯값, API 키 = "이름.하위"
                if isinstance(spec[0], str) and spec[0].startswith("COMFY_DYNAMICCOMBO"):
                    for o in spec[1].get("options", []):
                        if o["key"] == v:
                            for sname in o.get("inputs", {}).get("required", {}):
                                if vi < len(vals):
                                    inputs[f"{name}.{sname}"] = vals[vi]; vi += 1
            if name in linked:
                inputs[name] = linked[name]
        for k in set(linked) - set(names):
            inputs[k] = linked[k]
        api[str(n["id"])] = {"class_type": t, "inputs": inputs}
    return api


def defaults(info, cls, **over):
    out = {}
    for sec in ("required", "optional"):
        for k, spec in info[cls]["input"].get(sec, {}).items():
            if len(spec) > 1 and isinstance(spec[1], dict) and "default" in spec[1]:
                out[k] = spec[1]["default"]
            elif isinstance(spec[0], list) and spec[0]:
                out[k] = spec[0][0]
            elif spec[0] == "COMBO" and len(spec) > 1 and spec[1].get("options"):
                out[k] = spec[1]["options"][0]
    out.update(over)
    return {"class_type": cls, "inputs": out}


def one(p, cls):
    ids = [k for k, n in p.items() if n["class_type"] == cls]
    if len(ids) != 1:
        raise SystemExit(f"템플릿 모양이 바뀜: {cls} 노드가 {len(ids)}개 (1개여야 함) — 작업법 '템플릿이 바뀌면' 절")
    return ids[0]


def consumers(p, nid, slot=0):
    return [(k, name) for k, n in p.items() for name, v in n["inputs"].items() if v == [nid, slot]]


def resolve_switches(p):
    # 스위치를 고른 쪽 연결로 바꿔 끼움 (값이 Boolean 고정이면). 안 쓰는 가지(Pixal3D)는 뒤에서 잘림
    for nid in [k for k, n in p.items() if n["class_type"] == "ComfySwitchNode"]:
        s = p[nid]["inputs"]["switch"]
        if isinstance(s, list):
            src = p[s[0]]
            if src["class_type"] != "PrimitiveBoolean":
                raise SystemExit("스위치 값이 고정 Boolean 이 아님 — 템플릿이 바뀜")
            s = src["inputs"]["value"]
        chosen = p[nid]["inputs"]["on_true" if s else "on_false"]
        for k, name in consumers(p, nid):
            p[k]["inputs"][name] = chosen
        del p[nid]


def prune(p, keep_outputs):
    seen, stack = set(), list(keep_outputs)
    while stack:
        k = stack.pop()
        if k in seen:
            continue
        seen.add(k)
        stack += [v[0] for v in p[k]["inputs"].values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)]
    return {k: v for k, v in p.items() if k in seen}


def upload(server, data, filename, subfolder=""):
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),
             data, f'\r\n--{b}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue'.encode()]
    if subfolder:
        parts.append(f'\r\n--{b}\r\nContent-Disposition: form-data; name="subfolder"\r\n\r\n{subfolder}'.encode())
    parts.append(f"\r\n--{b}--\r\n".encode())
    req = urllib.request.Request(server + "/upload/image", b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={b}"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def run(server, prompt):
    body = json.dumps({"prompt": prompt, "client_id": str(uuid.uuid4())}).encode()
    try:
        pid = json.load(urllib.request.urlopen(urllib.request.Request(server + "/prompt", body, {"Content-Type": "application/json"})))["prompt_id"]
    except urllib.error.HTTPError as e:
        raise SystemExit("서버가 거절: " + e.read().decode()[:3000])
    t0 = time.time(); last = 0
    while True:
        time.sleep(3)
        h = json.load(get(server, f"/history/{pid}"))
        if pid in h and (h[pid]["status"].get("completed") or h[pid]["status"].get("status_str") == "error"):
            break
        if time.time() - last > 60:
            print(f"  …진행 중 {(time.time() - t0) / 60:.0f}분", flush=True); last = time.time()
    st = h[pid]["status"]
    for m in st.get("messages", []):
        if m[0] == "execution_error":
            raise SystemExit("실행 오류: " + json.dumps(m[1], ensure_ascii=False)[:3000])
    print(f"  끝: {st.get('status_str')} · {(time.time() - t0) / 60:.1f}분", flush=True)
    return h[pid].get("outputs", {})


def fetch_output(server, outputs, nid):
    for v in outputs.get(nid, {}).values():
        for f in v if isinstance(v, list) else []:
            if isinstance(f, dict) and str(f.get("filename", "")).endswith(".glb"):
                q = urllib.parse.urlencode({"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": f.get("type", "output")})
                return get(server, "/view?" + q).read()
    raise SystemExit(f"결과 파일을 못 찾음 (노드 {nid}): {json.dumps(outputs.get(nid), ensure_ascii=False)[:500]}")


def choices(info, cls, field):
    # 고를 수 있는 값 목록: 옛 형식 [[a, b]] 과 새 형식 ["COMBO", {"options": [a, b]}] 둘 다
    spec = info.get(cls, {}).get("input", {}).get("required", {}).get(field, [[]])
    if isinstance(spec[0], list):
        return spec[0]
    return spec[1].get("options", []) if len(spec) > 1 and isinstance(spec[1], dict) else []


def check(server, info):
    bad = [c for c in NEED_NODES if c not in info]
    for cls, (field, fname) in NEED_MODELS.items():
        if fname not in choices(info, cls, field):
            bad.append(f"모델 {fname}")
    bad += [f"모델 {v}" for v in NEED_VAES if v not in choices(info, "VAELoader", "vae_name")]
    try:
        get(server, "/templates/" + TEMPLATE)
    except Exception:
        bad.append(f"템플릿 {TEMPLATE} (ComfyUI 0.46 이상 필요)")
    return bad


def make(a):
    info = json.load(get(a.server, "/object_info"))
    bad = check(a.server, info)
    if bad:
        raise SystemExit("빠진 것: " + ", ".join(bad) + " — 작업법 2절대로 설치")
    p = ui_to_api(json.load(get(a.server, "/templates/" + TEMPLATE)), info)

    up = upload(a.server, open(a.image, "rb").read(), f"char3d_{a.name}.png")
    p[one(p, "LoadImage")]["inputs"]["image"] = (up.get("subfolder") + "/" if up.get("subfolder") else "") + up["name"]
    p[one(p, "PrimitiveBoolean")]["inputs"]["value"] = True            # true = TRELLIS.2 가지
    resolve_switches(p)
    p[one(p, "Trellis2UpsampleStage")]["inputs"]["target_resolution"] = a.up
    for k, n in p.items():                                                # 텍스처 크기 (템플릿 4096 → 게임용)
        if n["class_type"] == "PrimitiveInt" and n["inputs"].get("value") == 4096:
            n["inputs"]["value"] = a.tex
    p[one(p, "BakeNormalMapFromMesh")]["inputs"]["resolution"] = a.tex
    p[one(p, "BakeAmbientOcclusion")]["inputs"]["resolution"] = min(a.tex, 1024)

    # 70만 면(DecimateMesh) 뒤에 LATO.2 저폴리를 끼움 → 뒤의 UV 펼치기·텍스처 굽기가 저폴리를 받음
    dec = one(p, "DecimateMesh")
    lato = defaults(info, "LATO2Remesh", vertex_count=a.verts, seed=42, filename_prefix=f"char3d/{a.name}_lato2")
    lato["inputs"]["mesh"] = [dec, 0]
    lato["inputs"].pop("model_file", None); lato["inputs"].pop("input_path", None)
    for k, name in consumers(p, dec):
        p[k]["inputs"][name] = ["900", 0]
    p["900"] = lato

    save = one(p, "Save3DAdvanced")
    p[save]["inputs"]["filename_prefix"] = f"char3d/{a.name}"
    keep = [save]
    if not a.no_rig:
        src = p[save]["inputs"]["model_3d"]                                 # 텍스처 입힌 저폴리 glb
        p["901"] = defaults(info, "SkinTokensLoader")
        rig = defaults(info, "SkinTokensRig", filename_prefix=f"char3d/{a.name}_rig_raw", convention="Mixamo")
        rig["inputs"].update({"model": ["901", 0], "mesh": src})
        p["902"] = rig
        p["903"] = {"class_type": "Save3DAdvanced", "inputs": {**p[save]["inputs"], "model_3d": ["902", 0],
                                                                 "filename_prefix": f"char3d/{a.name}_rigged"}}
        keep.append("903")
    p = prune(p, keep)
    print(f"실행: 노드 {len(p)}개 · 정점 {a.verts} · 텍스처 {a.tex} · 업샘플 {a.up} · 리깅 {'없음' if a.no_rig else '있음'}", flush=True)
    outs = run(a.server, p)

    import os
    os.makedirs(a.out, exist_ok=True)
    static = os.path.join(a.out, f"{a.name}_static.glb")
    open(static, "wb").write(fetch_output(a.server, outs, save))
    print("저장:", static)
    if not a.no_rig:
        raw = fetch_output(a.server, outs, "903")
        final = os.path.join(a.out, f"{a.name}.glb")
        open(final, "wb").write(rename_bones(raw))
        print("저장:", final)


# ---------- 뼈 이름 다시 붙이기 ----------
# SkinTokens 의 Mixamo 이름 붙이기는 사슬을 뒤섞어 붙였다(척추에 다리 이름 등). 이름은 버리고 위치·사슬로 다시 붙인다.
# glTF 는 +Z 가 캐릭터 앞 → 캐릭터의 왼쪽 = +X. 사람형(두 팔·두 다리) 전제 — 아니면 Extra_번호 로 남고 경고.
def rename_bones(glb: bytes) -> bytes:
    import numpy as np
    n = struct.unpack("<I", glb[12:16])[0]
    j = json.loads(glb[20:20 + n]); rest = glb[20 + n:]
    binoff = 20 + n + 8
    sk = j["skins"][0]; joints = sk["joints"]
    a = j["accessors"][sk["inverseBindMatrices"]]; bv = j["bufferViews"][a["bufferView"]]
    M = np.frombuffer(glb, np.float32, a["count"] * 16, binoff + bv.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, 4, 4).transpose(0, 2, 1)
    pos = {node: np.linalg.inv(M[i])[:3, 3] for i, node in enumerate(joints)}
    kids = {node: [c for c in j["nodes"][node].get("children", []) if c in pos] for node in joints}
    parent = {c: p for p in joints for c in kids[p]}
    root = next(x for x in joints if x not in parent)
    height = max(v[1] for v in pos.values()) - min(v[1] for v in pos.values())

    def depth(x):
        return 1 + max([depth(c) for c in kids[x]], default=0)

    def chain(start):
        out = [start]
        while kids[out[-1]]:
            out.append(max(kids[out[-1]], key=depth))
        return out

    names = {root: "Hips"}
    try:
        up = [c for c in kids[root] if any(pos[d][1] > pos[root][1] + 0.05 * height for d in chain(c))]
        down = [c for c in kids[root] if c not in up]
        reach = 0.15 * height
        body = chain(up[0])
        chest = next(b for b in body if len([c for c in kids[b] if abs(pos[chain(c)[-1]][0]) > reach]) >= 2)
        for i, b in enumerate(body[:body.index(chest) + 1]):
            names[b] = ["Spine", "Spine1", "Spine2", "Spine3"][min(i, 3)]
        arms = [c for c in kids[chest] if abs(pos[chain(c)[-1]][0]) > reach]
        for c in kids[chest]:
            if c not in arms:
                for i, b in enumerate(chain(c)):
                    names[b] = ["Neck", "Head", "HeadTop"][i] if i < 3 else f"HeadTop_End{i - 2}"
        for arm in arms:
            side = "Left" if pos[chain(arm)[-1]][0] > 0 else "Right"
            seq = [arm]
            while len(kids[seq[-1]]) == 1:
                seq.append(kids[seq[-1]][0])
            labels = {6: ["Shoulder", "Arm", "ArmTwist", "ForeArm", "ForeArmTwist", "Hand"],
                      5: ["Shoulder", "Arm", "ForeArm", "ForeArmTwist", "Hand"],
                      4: ["Shoulder", "Arm", "ForeArm", "Hand"], 3: ["Arm", "ForeArm", "Hand"]}.get(len(seq))
            for k, b in enumerate(seq):
                names[b] = side + (labels[k] if labels else f"ArmBone{k}")
            names[seq[-1]] = side + "Hand"
            fn = ["Thumb", "Index", "Middle", "Ring", "Pinky"]
            for k, f in enumerate(sorted(kids[seq[-1]], key=lambda c: -pos[c][2])):
                for m, b in enumerate(chain(f)):
                    names[b] = f"{side}Hand{fn[min(k, 4)]}{m + 1}"
        for lr in down:
            legs = kids[lr] if len(kids[lr]) >= 2 else [lr]
            if legs != [lr]:
                names[lr] = "LegRoot"
            for c in legs:
                side = "Left" if pos[c][0] > 0 else "Right"
                seq = chain(c)
                labels = {5: ["UpLeg", "UpLegTwist", "Leg", "Foot", "ToeBase"], 4: ["UpLeg", "Leg", "Foot", "ToeBase"],
                          3: ["UpLeg", "Leg", "Foot"]}.get(len(seq))
                for k, b in enumerate(seq):
                    names[b] = side + (labels[k] if labels else f"LegBone{k}")
    except (StopIteration, IndexError):
        print("경고: 사람형(두 팔·두 다리) 구조가 아님 — 찾은 것까지만 이름 붙임")
    for x in joints:
        names.setdefault(x, f"Extra_{x}")
    seen = {}
    for x in joints:                                            # 겹치면 뒤에 번호
        nm = names[x]; seen[nm] = seen.get(nm, 0) + 1
        if seen[nm] > 1:
            names[x] = f"{nm}_{seen[nm]}"
    for node, nm in names.items():
        j["nodes"][node]["name"] = nm
    core = ["Hips", "Spine", "Neck", "Head", "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand", "RightHand",
            "LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg", "LeftFoot", "RightFoot"]
    miss = [c for c in core if c not in names.values()]
    extra = sum(1 for v in names.values() if v.startswith("Extra_"))
    print(f"뼈 {len(joints)}개 · 기본 뼈 빠짐 {miss or '없음'} · 이름 못 붙임 {extra}개")
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    return glb[:8] + struct.pack("<I", 20 + len(js) + len(rest)) + struct.pack("<I", len(js)) + glb[16:20] + js + rest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("image"); m.add_argument("name"); m.add_argument("out")
    m.add_argument("--server", default="http://127.0.0.1:8188")
    m.add_argument("--verts", type=int, default=2500)
    m.add_argument("--tex", type=int, default=1024)
    m.add_argument("--up", type=int, default=1536)
    m.add_argument("--no-rig", action="store_true")
    r = sub.add_parser("rename"); r.add_argument("src"); r.add_argument("dst")
    c = sub.add_parser("check"); c.add_argument("--server", default="http://127.0.0.1:8188")
    a = ap.parse_args()
    if a.cmd == "make":
        make(a)
    elif a.cmd == "rename":
        open(a.dst, "wb").write(rename_bones(open(a.src, "rb").read()))
    else:
        b = check(a.server, json.load(get(a.server, "/object_info")))
        print("준비됨" if not b else "빠진 것: " + ", ".join(b))
