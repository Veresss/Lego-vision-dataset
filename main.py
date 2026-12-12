import random
import bmesh
import bpy
import time
import fnmatch
import math
import mathutils
import os

def create_infinite_background(floor_kind="random"):
# 1. Alap sík hozása (elég nagy, hogy a görbület a leejtési zónán kívül maradjon)
  bpy.ops.mesh.primitive_plane_add(size=8, location=(0, 0, 0))
  bg = bpy.context.active_object
  bg.name = "Infinite_Background"

  # 2. BMesh használata a hátsó él extrudálásához és beveleléséhez
  me = bg.data
  bm = bmesh.new()
  bm.from_mesh(me)

  # Megkeressük a hátsó élt (ahol a Y koordináta a legnagyobb)
  max_y = max(v.co.y for v in bm.verts)
  back_edges = [
      e for e in bm.edges if all(abs(v.co.y - max_y) < 1e-5 for v in e.verts)
  ]

  # Extrudálás felfelé (+Z)
  res = bmesh.ops.extrude_face_region(bm, geom=back_edges)
  verts_extruded = [
      elem for elem in res["geom"] if isinstance(elem, bmesh.types.BMVert)
  ]
  for v in verts_extruded:
    v.co.z += 3  # Fal magassága

  # Bevel (lekerekítés) alkalmazása a hajlított átmenethez
  bevel_edges = [
      e
      for e in bm.edges
      if any(v in verts_extruded for v in e.verts)
      and any(v.co.z < 1e-5 for v in e.verts)
  ]
  bmesh.ops.bevel(bm, geom=bevel_edges, offset=2.0, segments=12, profile=0.5)
  bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

  # Változások visszaírása a mesh-be
  bm.to_mesh(me)
  bm.free()

  # Shade Smooth engedélyezése a lágy felületért
  for poly in me.polygons:
    poly.use_smooth = True

  # 3. Meglévő (pl. BlenderKit-ből behozott) hardwood / carpet anyag keresése és hozzárendelése
  # (Nem hozunk létre új anyagot!)
  hardwood_mats = [
      m for m in bpy.data.materials if "hardwood" in m.name.lower()
  ]
  print(hardwood_mats)
  carpet_mats = [m for m in bpy.data.materials if "carpet" in m.name.lower()]

  chosen_mat = None
  if floor_kind == "hardwood":
    chosen_mat = random.choice(hardwood_mats) if hardwood_mats else None
  elif floor_kind == "carpet":
    chosen_mat = random.choice(carpet_mats) if carpet_mats else None
  else:  # "random": padló (hardwood) vagy szőnyeg (carpet) közül választ
    candidates = hardwood_mats + carpet_mats
    chosen_mat = random.choice(candidates) if candidates else None

  bg.data.materials.clear()
  if chosen_mat:
    bg.data.materials.append(chosen_mat)
    print(f"BlenderKit anyag hozzárendelve: {chosen_mat.name}")
  else:
    print(
        "Figyelem: Nem található betöltött 'hardwood' vagy 'carpet' anyag a"
        " bpy.data.materials listában. Tölts be legalább egyet a BlenderKit"
        " panelen!"
    )

def delete_mesh_objects():
    if bpy.context.scene.rigidbody_world is not None:
        bpy.ops.ptcache.free_bake_all()
    for obj in list(bpy.data.objects):
        if (
            fnmatch.fnmatch(obj.name, "Infinite_Background*")
            or fnmatch.fnmatch(obj.name, "Containment_*")
            or fnmatch.fnmatch(obj.name, "LegoGroundPlane*")
            or fnmatch.fnmatch(obj.name, "LEGO_*")
            or fnmatch.fnmatch(obj.name, "*.dat*")
        ):
            bpy.data.objects.remove(obj, do_unlink=True)

def create_containment_box(half_size=0.8, wall_height=5.5, wall_thickness=0.2):
    """
    Láthatatlan (drótvázas, renderelésből rejtett) határolódobozt és tömör BOX padlót hoz létre,
    hogy a leejtett LEGO elemek se ki ne pattanjanak, se át ne essenek a padlón.
    """
    floor_thickness = 1.0
    span = half_size * 2 + wall_thickness * 2
    colliders = [
        # (név, lokáció, méret_xyz)
        ("Containment_Floor", (0.0, 0.0, -floor_thickness / 2),
         (span, span, floor_thickness)),
        ("Containment_Wall_North", (0.0, half_size + wall_thickness / 2, wall_height / 2),
         (span, wall_thickness, wall_height)),
        ("Containment_Wall_South", (0.0, -half_size - wall_thickness / 2, wall_height / 2),
         (span, wall_thickness, wall_height)),
        ("Containment_Wall_East", (half_size + wall_thickness / 2, 0.0, wall_height / 2),
         (wall_thickness, half_size * 2, wall_height)),
        ("Containment_Wall_West", (-half_size - wall_thickness / 2, 0.0, wall_height / 2),
         (wall_thickness, half_size * 2, wall_height)),
    ]

    for name, loc, dim in colliders:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
        wall = bpy.context.active_object
        wall.name = name
        wall.scale = dim
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

        # Csak drótváz nézet a viewportban, és ne jelenjen meg a renderelésen
        wall.display_type = 'WIRE'
        wall.hide_render = True

        # Passzív merevtest (analitikus BOX ütköző — nem szivárog át alatta semmi)
        bpy.ops.rigidbody.object_add(type="PASSIVE")
        wall.rigid_body.collision_shape = "BOX"
        wall.rigid_body.use_margin = True
        wall.rigid_body.collision_margin = 0.001
        wall.rigid_body.restitution = 0.1

def setup_dynamic_lighting():
  # 1. Korábbi dinamikus fények törlése
  for obj in bpy.data.objects:
    if obj.type == "LIGHT" and "Dynamic_Light" in obj.name:
      bpy.data.objects.remove(obj, do_unlink=True)

  # 2. Fényforrások konfigurációja
  light_configs = [
      {
          "name": "Dynamic_Light_Key",
          "energy_range": (800, 2500),
          "pos_range": ((-4, -4, 3), (4, -1, 7)),
      },
      {
          "name": "Dynamic_Light_Fill",
          "energy_range": (300, 1000),
          "pos_range": ((2, -4, 2), (5, 2, 5)),
      },
      {
          "name": "Dynamic_Light_Rim",
          "energy_range": (500, 1500),
          "pos_range": ((-3, 2, 3), (3, 5, 6)),
      },
  ]

  scene_center = (0, 0, 0)

  for config in light_configs:
    # Area light létrehozása
    light_data = bpy.data.lights.new(name=config["name"], type="AREA")
    light_obj = bpy.data.objects.new(
        name=config["name"], object_data=light_data
    )
    bpy.context.collection.objects.link(light_obj)

    # Intenzitás és méret
    light_data.energy = random.uniform(
        config["energy_range"][0], config["energy_range"][1]
    )
    light_data.size = random.uniform(1.5, 4.0)

    # Pozíció
    min_p, max_p = config["pos_range"]
    light_obj.location = (
        random.uniform(min_p[0], max_p[0]),
        random.uniform(min_p[1], max_p[1]),
        random.uniform(min_p[2], max_p[2]),
    )

    # Szín beállítása közvetlen RGB-vel (biztonságos módszer hiba nélkül)
    color_type = random.choice(["warm", "neutral", "cool"])
    if color_type == "warm":
      # Meleg, sárgás/izzószerű fény
      light_data.color = (
          1.0,
          random.uniform(0.85, 0.95),
          random.uniform(0.7, 0.85),
      )
    elif color_type == "cool":
      # Hideg, kékes neon fény
      light_data.color = (
          random.uniform(0.8, 0.9),
          random.uniform(0.9, 0.95),
          1.0,
      )
    else:
      # Semleges fehér fény
      light_data.color = (1.0, 1.0, 1.0)

    # A fények ráfordítása a jelenet közepére
    direction = (
        scene_center[0] - light_obj.location.x,
        scene_center[1] - light_obj.location.y,
        scene_center[2] - light_obj.location.z,
    )
    v = mathutils.Vector(direction).normalized()
    light_obj.rotation_euler = v.to_track_quat("-Z", "Y").to_euler()

  print("Dinamikus világítás sikeresen frissítve (RGB alapú színezéssel)!")

# Hivatalos / reprezentatív LEGO színek RGB palettája
LEGO_PALETTE = [
    (1.0, 0.0, 0.0, 1.0),  # Piros (Red)
    (0.0, 0.2, 0.6, 1.0),  # Kék (Blue)
    (1.0, 0.8, 0.0, 1.0),  # Sárga (Yellow)
    (0.0, 0.5, 0.2, 1.0),  # Zöld (Green)
    (0.1, 0.1, 0.1, 1.0),  # Fekete (Black)
    (0.8, 0.8, 0.8, 1.0),  # Világosszürke (Light Bluish Gray)
    (0.9, 0.5, 0.0, 1.0),  # Narancs (Orange)
    (0.6, 0.1, 0.1, 1.0),  # Sötétvörös (Dark Red)
]

def randomize_lego_transform_and_color(obj_name, half_size=0.8, spawn_z=None):
    obj = bpy.data.objects.get(obj_name)
    if not obj:
        return

    # BIZTONSÁG: Mindent kijelöletlenné teszünk, nehogy a súlypont-igazítás másra is hasson
    bpy.ops.object.select_all(action='DESELECT')

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Súlypont tökéletes középre helyezése
    bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')

    # Véletlenszerű forgatás
    obj.rotation_euler = (
        random.uniform(0, math.radians(360)),
        random.uniform(0, math.radians(360)),
        random.uniform(0, math.radians(360)),
    )
    bpy.context.view_layer.update()

    # Elhelyezés a határolódobozon BELÜL (hogy ne szülessen a falba vagy falon kívülre)
    max_radius = max(obj.dimensions.x, obj.dimensions.y, obj.dimensions.z) * 0.5
    safe_xy = max(0.05, half_size - max_radius - 0.03)
    obj.location.x = random.uniform(-safe_xy, safe_xy)
    obj.location.y = random.uniform(-safe_xy, safe_xy)
    target_z = spawn_z if spawn_z is not None else random.uniform(1.5, 3.5)
    obj.location.z = max(target_z, max_radius + 0.2)

    # Merevtest fizika
    bpy.ops.rigidbody.object_add(type="ACTIVE")
    obj.rigid_body.mass = 1.0
    obj.rigid_body.collision_shape = "CONVEX_HULL"
    obj.rigid_body.use_margin = True
    obj.rigid_body.collision_margin = 0.002

    # Színezés (saját anyag elemenként, mert az importldraw közös ShaderNodeGroup-os anyagot használ)
    selected_color = random.choice(LEGO_PALETTE)
    mat = bpy.data.materials.new(name=f"{obj.name}_Mat")
    mat.use_nodes = True
    mat.diffuse_color = selected_color

    bsdf = next(
        (n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None
    )
    if bsdf:
        bsdf.inputs["Base Color"].default_value = selected_color
        bsdf.inputs["Roughness"].default_value = random.uniform(0.1, 0.25)

    obj.data.materials.clear()
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.material_index = 0

def consolidate_lego_mesh(new_objs, part_name):
    # Az importldraw bonyolultabb elemeknél csak a gyökér Empty-t jelöli ki, ezért az összes új objektumot begyűjtjük
    bpy.context.view_layer.update()

    meshes = [obj for obj in new_objs if obj.type == 'MESH' and len(obj.data.vertices) > 0]
    others = [obj for obj in new_objs if obj not in meshes]

    if not meshes:
        for obj in others:
            bpy.data.objects.remove(obj, do_unlink=True)
        return None

    # Világtranszformáció rásütése közvetlenül a vertexekre (multi-user és mély hierarchia esetén sem dob hibát)
    for m in meshes:
        world_mat = m.matrix_world.copy()
        m.parent = None
        m.hide_viewport = False
        m.hide_set(False)
        if m.data.users > 1:
            m.data = m.data.copy()
        m.data.transform(world_mat)
        if world_mat.determinant() < 0:
            m.data.flip_normals()
        m.matrix_world = mathutils.Matrix.Identity(4)

    # Összes háló egyesítése egyetlen objektummá
    bpy.ops.object.select_all(action='DESELECT')
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    joined_lego = bpy.context.active_object
    joined_lego.name = f"LEGO_{part_name}"

    # Felesleges Empty / üres segédobjektumok törlése
    for obj in others:
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass

    return joined_lego.name

def mass_import(half_size=0.8, item_count=10):
    parts_dir = r"E:\Users\vcsab\Downloads\ldraw\parts"

    if os.path.exists(parts_dir):
        dat_files = [f for f in os.listdir(parts_dir) if f.lower().endswith(".dat")]
        kivalasztott_fajlok = random.sample(dat_files, min(item_count, len(dat_files)))

        for idx, file_name in enumerate(kivalasztott_fajlok):
            dat_file_path = os.path.join(parts_dir, file_name)

            # BIZTONSÁG 2: Importálás előtt minden korábbi elemet elengedünk!
            bpy.ops.object.select_all(action='DESELECT')
            existing_objs = set(bpy.data.objects)

            try:
                bpy.ops.import_scene.importldraw(
                    filepath=dat_file_path,
                    realScale=4,
                    look="normal",
                    addEnvironment=False,
                    positionCamera=False,
                    importCameras=False,
                    linkParts=False,
                    instanceStuds=False,
                    positionOnGround=False,
                )
            except Exception as e:
                print(f"Hiba történt a(z) {file_name} importálásakor: {e}")

            new_objs = [o for o in bpy.data.objects if o not in existing_objs]
            joined_name = consolidate_lego_mesh(new_objs, file_name)
            if joined_name:
                spawn_z = 1.2 + idx * 0.35 + random.uniform(0.0, 0.1)
                randomize_lego_transform_and_color(joined_name, half_size=half_size, spawn_z=spawn_z)

        # Másodpercenkénti számítás (aláesés ellen)
        if bpy.context.scene.rigidbody_world is None:
            bpy.ops.rigidbody.world_add()
        rbw = bpy.context.scene.rigidbody_world
        rbw.substeps_per_frame = 60
        rbw.solver_iterations = 50
        sim_frames = 120
        bpy.context.scene.frame_end = max(bpy.context.scene.frame_end, sim_frames)
        rbw.point_cache.frame_start = 1
        rbw.point_cache.frame_end = max(rbw.point_cache.frame_end, sim_frames)

        print("Fizikai szimuláció futtatása az összes elemen...")
        bpy.context.scene.frame_set(1)
        for frame in range(1, sim_frames + 1):
            bpy.context.scene.frame_set(frame)

        print(f"Sikeresen beimportálva és leejtve {len(kivalasztott_fajlok)} elem!")
    else:
        print(f"Hiba: A megadott könyvtár nem található: {parts_dir}")

# Futtatás
BOX_HALF_SIZE = 0.8
delete_mesh_objects()
create_infinite_background(floor_kind="random")
create_containment_box(half_size=BOX_HALF_SIZE, wall_height=5.5, wall_thickness=0.2)
setup_dynamic_lighting()

mass_import(half_size=BOX_HALF_SIZE, item_count=20)
