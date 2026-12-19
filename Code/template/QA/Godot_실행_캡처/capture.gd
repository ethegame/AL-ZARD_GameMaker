# capture.gd — 정해진 프레임에 화면을 PNG 로 남기고 정해진 프레임에 끝낸다 (Godot 4). AL-ZARD_GameMaker 가 들고 있는 파일.
# 쓰는 법: 게임 폴더로 복사 → 프로젝트 설정 → 자동 로드 **맨 위**에 이름 "Capture" 로 넣는다 (--seed 가 다른 자동 로드보다 먼저 걸리게).
# 실행: <Godot> --fixed-fps 60 --path <게임 폴더> --log-file <로그> -- --shots=30,38,60 --out=<폴더> --quit-at=90 --seed=1
#   --shots=프레임,…   그 프레임 화면을 <폴더>/f0030.png 처럼 저장     --every=N  N 프레임마다 저장
#   --quit-at=N        N 프레임에 끝냄                                  --seed=N   전역 난수 시드 고정 (같은 판 다시 보기)
# 프레임 번호 = 이 노드가 준비된 뒤 지난 프레임. 게임 쪽 로그에도 같은 번호를 쓰려면 Capture.frame().
# 인자가 없으면 아무것도 안 한다 — 평소 실행·출시 빌드에 남아 있어도 된다 (데모 빌드에선 빼는 게 깔끔).
extends Node

var start_frame: int = 0
var _shots: Array[int] = []
var _every: int = 0
var _out_dir: String = ""
var _quit_at: int = -1

func _init() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--seed="):
			seed(int(a.substr(7)))

func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--shots="):
			for s in a.substr(8).split(","):
				_shots.append(int(s))
		elif a.begins_with("--every="):
			_every = int(a.substr(8))
		elif a.begins_with("--out="):
			_out_dir = a.substr(6)
		elif a.begins_with("--quit-at="):
			_quit_at = int(a.substr(10))
	if _out_dir != "":
		DirAccess.make_dir_recursive_absolute(_out_dir)
		if DisplayServer.get_name() == "headless":
			push_error("[SHOT] --headless 는 그림을 안 그려 화면이 저장되지 않는다 (오류도 안 남) — --headless 를 빼고 창을 띄워 돌린다")
	start_frame = Engine.get_process_frames()

func frame() -> int:
	return Engine.get_process_frames() - start_frame

func _process(_delta: float) -> void:
	var f := frame()
	if _out_dir != "" and (f in _shots or (_every > 0 and f % _every == 0)):
		_shot(f)
	if _quit_at >= 0 and f >= _quit_at:
		print("[QUIT] f=%d" % f)
		get_tree().quit()

func _shot(f: int) -> void:
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	var path := _out_dir.path_join("f%04d.png" % f)
	img.save_png(path)
	print("[SHOT] f=%d %s" % [f, path])
