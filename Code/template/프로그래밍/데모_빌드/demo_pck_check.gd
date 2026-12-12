# 데모·출시 pck 점검기 (Godot 4, 추가 설치 없음)
# 쓰는 법: godot --headless --script demo_pck_check.gd -- <파일.pck> [금지어1 금지어2 ...]
# 금지어를 안 주면 기본: debug/ experiments/ cheat secret test/ dev_
# 끝 코드: 0 = 깨끗, 1 = 금지어 걸림, 2 = 못 읽음
extends SceneTree

const DEFAULT_BANNED := ["debug/", "experiments/", "cheat", "secret", "test/", "dev_"]

func _init() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty():
		printerr("쓰는 법: -- <파일.pck> [금지어...]")
		quit(2); return
	var banned: Array = DEFAULT_BANNED if args.size() == 1 else args.slice(1)
	var files := _list_pck(args[0])
	if files.is_empty():
		quit(2); return
	var hits := 0
	for p in files:
		for w in banned:
			if p.to_lower().contains(String(w).to_lower()):
				print("걸림  [%s]  %s" % [w, p]); hits += 1; break
	print("파일 %d개 · 걸림 %d개 · 금지어 %s" % [files.size(), hits, str(banned)])
	quit(1 if hits > 0 else 0)

func _list_pck(path: String) -> PackedStringArray:
	var out := PackedStringArray()
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		printerr("못 엶: ", path); return out
	var start := 0
	if f.get_32() != 0x43504447: # "GDPC" — 실행 파일에 붙은 pck 면 끝에서 찾음
		f.seek_end(-4)
		if f.get_32() != 0x43504447:
			printerr("pck 아님: ", path); return out
		f.seek_end(-12); var size := f.get_64()
		start = f.get_position() - size - 8 # Godot file_access_pack.cpp 와 같은 식
		f.seek(start)
		if f.get_32() != 0x43504447:
			printerr("붙은 pck 못 찾음"); return out
	var fmt := f.get_32(); f.get_32(); f.get_32(); f.get_32()
	var flags := f.get_32()
	f.get_64() # file_base
	if fmt >= 3:
		var dir_ofs := f.get_64()
		f.seek(start + dir_ofs if (flags & 2) else dir_ofs)
	else:
		for i in 16: f.get_32()
	if flags & 1:
		printerr("목차가 암호화돼 목록을 못 읽음"); return out
	var n := f.get_32()
	for i in n:
		var l := f.get_32()
		var p := f.get_buffer(l).get_string_from_utf8()
		f.get_64(); f.get_64(); f.get_buffer(16); f.get_32()
		out.append(p if p.begins_with("res://") else "res://" + p)
	return out
