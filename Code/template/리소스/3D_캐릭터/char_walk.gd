class_name CharWalk
## char3d.py 로 만든 캐릭터(.glb)에 코드로 걷기·대기 동작을 붙인다 (Godot 4).
## 쓰는 법: var model = preload("res://assets/3d/goblin.glb").instantiate(); add_child(model); CharWalk.attach(model)
##          → model 안의 AnimationPlayer 가 "walk"(1초 반복)·"idle"(2초 반복)을 가짐. 이동은 게임 코드가 한다(제자리 동작).
## 전제: 뼈 이름이 char3d.py 가 붙인 Mixamo 식(LeftUpLeg·LeftLeg·LeftArm…)이고, 뼈 축이 세계 축과 같다(SkinTokens 결과가 그랬음).
##       캐릭터는 +Z 를 본다. 다리를 앞으로 = X 축 음의 회전.

static func attach(model: Node, play := "walk") -> AnimationPlayer:
	var skel := _find_skeleton(model)
	if skel == null:
		push_error("CharWalk: Skeleton3D 없음 — 리깅 안 된 glb")
		return null
	var ap := AnimationPlayer.new()
	model.add_child(ap)
	ap.root_node = ap.get_path_to(model)
	var sp := model.get_path_to(skel)
	var lib := AnimationLibrary.new()
	lib.add_animation("walk", _walk(skel, sp))
	lib.add_animation("idle", _idle(skel, sp))
	ap.add_animation_library("", lib)
	if play != "":
		ap.play(play)
	return ap

static func _rx(d: float) -> Quaternion:
	return Quaternion(Vector3.RIGHT, deg_to_rad(d))

static func _rz(d: float) -> Quaternion:
	return Quaternion(Vector3.BACK, deg_to_rad(d))   # +Z 축 (Vector3.FORWARD 는 -Z 라 방향이 뒤집힘)

static func _rot(a: Animation, skel: Skeleton3D, sp: NodePath, bone: String, keys: Array) -> void:
	if skel.find_bone(bone) < 0:
		return   # 없는 뼈는 건너뜀 (다른 리그여도 멈추지 않게)
	var t := a.add_track(Animation.TYPE_ROTATION_3D)
	a.track_set_path(t, NodePath(str(sp) + ":" + bone))
	for k in keys:
		a.rotation_track_insert_key(t, k[0], k[1])

static func _pos(a: Animation, skel: Skeleton3D, sp: NodePath, bone: String, keys: Array) -> void:
	var i := skel.find_bone(bone)
	if i < 0:
		return
	var rest := skel.get_bone_rest(i).origin
	var t := a.add_track(Animation.TYPE_POSITION_3D)
	a.track_set_path(t, NodePath(str(sp) + ":" + bone))
	for k in keys:
		a.position_track_insert_key(t, k[0], rest + k[1])

static func _walk(skel: Skeleton3D, sp: NodePath) -> Animation:
	var a := Animation.new()
	a.length = 1.0
	a.loop_mode = Animation.LOOP_LINEAR
	var T := [0.0, 0.25, 0.5, 0.75, 1.0]
	var up_l := [-25, 0, 25, 0, -25]
	var knee_l := [5, 15, 10, 45, 5]      # 뒤에서 앞으로 넘어올 때(0.75) 무릎을 굽혀 발을 든다
	var up_r := [25, 0, -25, 0, 25]
	var knee_r := [10, 45, 5, 15, 10]
	var arm := [18, 0, -18, 0, 18]         # 팔은 같은 쪽 다리와 반대로
	var drop := 35.0                       # A포즈 팔을 몸 옆으로 내림
	var ul := []; var kl := []; var ur := []; var kr := []; var al := []; var ar := []
	for i in T.size():
		ul.append([T[i], _rx(up_l[i])]); kl.append([T[i], _rx(knee_l[i])])
		ur.append([T[i], _rx(up_r[i])]); kr.append([T[i], _rx(knee_r[i])])
		al.append([T[i], _rx(arm[i]) * _rz(-drop)]); ar.append([T[i], _rx(-arm[i]) * _rz(drop)])   # 내린 뒤 앞뒤로
	_rot(a, skel, sp, "LeftUpLeg", ul); _rot(a, skel, sp, "LeftLeg", kl)
	_rot(a, skel, sp, "RightUpLeg", ur); _rot(a, skel, sp, "RightLeg", kr)
	_rot(a, skel, sp, "LeftArm", al); _rot(a, skel, sp, "RightArm", ar)
	_rot(a, skel, sp, "LeftForeArm", [[0.0, _rx(-15)], [1.0, _rx(-15)]])
	_rot(a, skel, sp, "RightForeArm", [[0.0, _rx(-15)], [1.0, _rx(-15)]])
	_rot(a, skel, sp, "Spine1", [[0.0, _rz(3)], [0.5, _rz(-3)], [1.0, _rz(3)]])
	# 골반: 발이 땅에 붙는 순간(0·0.5) 가장 낮고, 다리가 모이는 순간(0.25·0.75) 가장 높다
	var h := 0.012
	_pos(a, skel, sp, "Hips", [[0.0, Vector3(0, -h, 0)], [0.25, Vector3(0, 0, 0)], [0.5, Vector3(0, -h, 0)],
		[0.75, Vector3(0, 0, 0)], [1.0, Vector3(0, -h, 0)]])
	return a

static func _idle(skel: Skeleton3D, sp: NodePath) -> Animation:
	var a := Animation.new()
	a.length = 2.0
	a.loop_mode = Animation.LOOP_LINEAR
	_rot(a, skel, sp, "LeftArm", [[0.0, _rz(-35)], [2.0, _rz(-35)]])
	_rot(a, skel, sp, "RightArm", [[0.0, _rz(35)], [2.0, _rz(35)]])
	_rot(a, skel, sp, "Spine1", [[0.0, _rx(0)], [1.0, _rx(-3)], [2.0, _rx(0)]])   # 숨쉬기
	_rot(a, skel, sp, "Head", [[0.0, _rz(0)], [1.0, _rz(2)], [2.0, _rz(0)]])
	return a

static func _find_skeleton(n: Node) -> Skeleton3D:
	if n is Skeleton3D:
		return n
	for c in n.get_children():
		var s := _find_skeleton(c)
		if s:
			return s
	return null
