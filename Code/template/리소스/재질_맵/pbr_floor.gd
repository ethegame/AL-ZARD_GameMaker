class_name PbrFloor
extends RefCounted
# pbr_maps.py --engine godot 이 낸 맵 한 벌(<이름>_albedo·_normal·_orm)로 바닥·벽 재질을 만든다.
# 쓰기: mesh.material_override = PbrFloor.material("res://assets/materials", "stone", 4.0)


static func material(folder: String, map_name: String, tiles: float = 1.0) -> StandardMaterial3D:
	var result := StandardMaterial3D.new()
	var orm: Texture2D = load(folder.path_join(map_name + "_orm.png"))
	result.albedo_texture = load(folder.path_join(map_name + "_albedo.png"))
	result.normal_enabled = true
	result.normal_texture = load(folder.path_join(map_name + "_normal.png"))
	result.ao_enabled = true
	result.ao_texture = orm
	result.ao_texture_channel = BaseMaterial3D.TEXTURE_CHANNEL_RED
	result.roughness_texture = orm
	result.roughness_texture_channel = BaseMaterial3D.TEXTURE_CHANNEL_GREEN
	result.metallic = 0.0
	result.uv1_scale = Vector3(tiles, tiles, 1.0)
	return result
