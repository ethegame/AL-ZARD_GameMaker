# juice.gd — 손맛 연출 모음 (Godot 4). AL-ZARD_GameMaker 가 들고 있는 파일 — 게임 폴더로 복사해 쓴다.
# 쓰는 법: 프로젝트 설정 → 자동 로드(Autoload)에 이 파일을 이름 "Juice" 로 넣는다. 그다음 어디서든
#   Juice.shake(0.4)                    화면 흔들림 (트라우마 더하기, 0~1 — 큰 사건 0.4~0.6, 작은 사건 0.1~0.2)
#   Juice.hitstop(0.06)                 맞는 순간 잠깐 멈춤 (초) — 게임 전체가 멈춤
#   Juice.hitstop_nodes([me, enemy], 0.06)  때린 쪽·맞은 쪽만 멈춤 — 다른 적·배경은 계속 움직임
#   Juice.flash(sprite)                 하얗게 번쩍 (CanvasItem)
#   Juice.squash(node, Vector2(1.3, 0.7)) 찌그러졌다 돌아오기 (Node2D·Control)
#   Juice.punch(node, 1.25)             커졌다 돌아오기
#   Juice.pop_text(parent, pos, "+30", Color.GOLD)  숫자가 튀어 오르다 사라짐
# 원리와 출처 = 같은 폴더 작업법.md. 숫자는 시작값 — 게임마다 다시 잰다.
extends Node

## 흔들림을 끄는 설정 (어지러운 사람용) — 설정 화면에서 이 값을 바꾼다
var shake_enabled: bool = true

## 흔들림 — 트라우마 방식 (Squirrel Eiserloh, GDC 2016): 흔들림 = 트라우마². 큰 일이 겹쳐도 상한 1.
@export var max_offset: Vector2 = Vector2(20, 20)   # 트라우마 1 일 때 최대 밀림(픽셀). Bevy 공식 예제(그 강연을 따른다고 밝힘) 20px
@export var max_roll: float = 0.05                  # 트라우마 1 일 때 최대 기울기(라디안, 약 3도). 기울기는 어지러우니 작게 — 0 이면 안 기움
@export var trauma_decay: float = 0.8               # 초당 줄어드는 트라우마 (Bevy 0.5 · KidsCanCode 0.8 — 짧은 게임은 빨리 가라앉게)
@export var noise_speed: float = 20.0               # 흔들림의 빠르기 (Bevy 20) — 랜덤 대신 노이즈라 프레임마다 덜 튄다

var trauma: float = 0.0
var _noise := FastNoiseLite.new()
var _t: float = 0.0
var _hitstop_left: float = 0.0
var _flash_shader: Shader

func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS   # 일시 정지·히트스톱 중에도 돈다
	_noise.noise_type = FastNoiseLite.TYPE_PERLIN
	_noise.seed = randi()
	_noise.frequency = 0.5   # 기본 0.01 이면 거의 안 움직인다 (실측: 0.5초에 0.05px)
	_flash_shader = Shader.new()
	_flash_shader.code = """
shader_type canvas_item;
uniform float flash : hint_range(0.0, 1.0) = 0.0;
uniform vec4 flash_color : source_color = vec4(1.0);
void fragment() {
	vec4 c = COLOR;   // Godot 4 의 COLOR 는 이미 텍스처 색이 곱해져 있다 — 또 곱하면 번쩍인 뒤 어두워짐 (2026-12-19 캡처로 찾음)
	COLOR = vec4(mix(c.rgb, flash_color.rgb, flash), c.a);
}
"""

func _process(delta: float) -> void:
	_t += delta
	var real_delta := delta / Engine.time_scale
	_update_hitstop(real_delta)
	_update_stopped_nodes(real_delta)
	_update_shake(delta)

# ── 흔들림 ─────────────────────────────────────────────
func shake(amount: float) -> void:
	if not shake_enabled:
		return
	trauma = clampf(trauma + amount, 0.0, 1.0)

func _update_shake(delta: float) -> void:
	var cam := get_viewport().get_camera_2d()
	if cam == null:
		trauma = 0.0
		return
	if trauma <= 0.0:
		cam.offset = Vector2.ZERO
		cam.rotation = 0.0
		return
	var s := trauma * trauma
	var k := _t * noise_speed
	cam.offset = Vector2(max_offset.x * s * _noise.get_noise_2d(k, 0.0), max_offset.y * s * _noise.get_noise_2d(0.0, k))
	cam.ignore_rotation = max_roll <= 0.0
	cam.rotation = max_roll * s * _noise.get_noise_2d(k, k)
	trauma = maxf(trauma - trauma_decay * delta, 0.0)

# ── 히트스톱 ────────────────────────────────────────────
# 게임 시간만 멈추고 이 노드는 계속 돈다. 겹치면 긴 쪽을 쓴다(더하지 않음 — 연타에 게임이 얼지 않게).
func hitstop(seconds: float, time_scale: float = 0.0) -> void:
	_hitstop_left = maxf(_hitstop_left, seconds)
	# 0 대신 아주 작은 값: delta ÷ time_scale 로 실제 프레임 시간을 되찾는다. 측정 fps 로 세면
	# 시작 1초 안(fps=0)과 --fixed-fps·--write-movie 캡처에서 멈춤이 안 걸렸다 (2026-12-19 실측).
	Engine.time_scale = maxf(time_scale, 0.0001)

func _update_hitstop(real_delta: float) -> void:
	if _hitstop_left <= 0.0:
		return
	_hitstop_left -= real_delta
	if _hitstop_left <= 0.0:
		Engine.time_scale = 1.0

# 대상만 멈춤: 멈춘 노드는 _process·트윈이 서고, 나머지는 계속 돈다. 같은 노드가 겹쳐 맞으면 긴 쪽 하나.
var _stopped: Dictionary = {}   # Node → [남은 초, 원래 process_mode]

func hitstop_nodes(nodes: Array, seconds: float) -> void:
	for n in nodes:
		if not is_instance_valid(n):
			continue
		if _stopped.has(n):
			_stopped[n][0] = maxf(_stopped[n][0], seconds)
		else:
			_stopped[n] = [seconds, n.process_mode]
			n.process_mode = Node.PROCESS_MODE_DISABLED

func is_stopped(node: Node) -> bool:
	return _stopped.has(node) or (_hitstop_left > 0.0)

func _update_stopped_nodes(real_delta: float) -> void:
	if _stopped.is_empty():
		return
	for n in _stopped.keys():
		if not is_instance_valid(n):
			_stopped.erase(n)
			continue
		_stopped[n][0] -= real_delta
		if _stopped[n][0] <= 0.0:
			n.process_mode = _stopped[n][1]
			_stopped.erase(n)

# ── 번쩍 ────────────────────────────────────────────────
# 그 노드에 이미 다른 셰이더가 있으면 건드리지 않고 modulate 로 대신한다.
func flash(item: CanvasItem, seconds: float = 0.08, color: Color = Color.WHITE) -> void:
	if item == null:
		return
	if item.material == null:
		var m := ShaderMaterial.new()
		m.shader = _flash_shader
		item.material = m
	var mat := item.material as ShaderMaterial
	if mat != null and mat.shader == _flash_shader:
		mat.set_shader_parameter("flash_color", color)
		mat.set_shader_parameter("flash", 1.0)
		var tw := item.create_tween()
		tw.tween_method(func(v: float): mat.set_shader_parameter("flash", v), 1.0, 0.0, seconds)
	else:
		var keep := item.modulate
		item.modulate = Color(3, 3, 3, keep.a)
		var tw2 := item.create_tween()
		tw2.tween_property(item, "modulate", keep, seconds)

# ── 찌그러짐·튕김 (애니메이션 12원칙의 squash & stretch) ──────
# to = 순간 모양 (가로로 퍼지면 세로는 줄여 부피를 지킨다: 1.3 × 0.7 쯤). 돌아올 땐 살짝 넘쳤다 돌아온다.
func squash(node: Node, to: Vector2 = Vector2(1.3, 0.7), seconds: float = 0.18) -> void:
	if node == null or not ("scale" in node):
		return
	var base: Vector2 = node.get_meta("juice_base_scale", node.scale)
	node.set_meta("juice_base_scale", base)
	node.scale = base * to
	var tw := node.create_tween()
	tw.tween_property(node, "scale", base, seconds).set_trans(Tween.TRANS_ELASTIC).set_ease(Tween.EASE_OUT)

func punch(node: Node, amount: float = 1.25, seconds: float = 0.2) -> void:
	squash(node, Vector2(amount, amount), seconds)

# ── 튀는 숫자 ───────────────────────────────────────────
# 위로 튀었다가 사라진다. 큰 값일수록 크게 — size 로 넘긴다.
func pop_text(parent: Node, pos: Vector2, text: String, color: Color = Color.WHITE, size: int = 28, seconds: float = 0.7) -> Label:
	if parent == null:
		return null
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", color)
	l.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.85))
	l.add_theme_constant_override("outline_size", maxi(size / 7, 2))
	l.z_index = 100
	parent.add_child(l)
	l.reset_size()
	l.pivot_offset = l.size / 2.0
	l.position = pos - l.size / 2.0
	l.scale = Vector2(0.4, 0.4)
	var tw := l.create_tween()
	tw.set_parallel(true)
	tw.tween_property(l, "scale", Vector2.ONE, 0.15).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	tw.tween_property(l, "position:y", l.position.y - 48.0, seconds).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	tw.tween_property(l, "modulate:a", 0.0, seconds * 0.4).set_delay(seconds * 0.6)
	tw.chain().tween_callback(l.queue_free)
	return l
