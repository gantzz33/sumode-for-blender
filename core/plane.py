# su_modeling_mode/core/plane.py

import bpy
from bpy_extras.view3d_utils import region_2d_to_origin_3d, region_2d_to_vector_3d
from mathutils.geometry import intersect_line_plane
from mathutils import Vector

class Workplane:
    """动态工作平面引擎 (完全体)"""
    def __init__(self):
        self.is_locked = False
        self.set_plane(Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0)))

    def set_plane(self, origin, normal):
        """设置平面属性，并同步计算局部的 X 和 Y 轴"""
        self.origin = origin
        self.normal = normal.normalized()
        
        # 计算平面上的局部二维坐标轴，用于后续画任意朝向的矩形
        world_z = Vector((0, 0, 1))
        # 如果法线完全朝上或朝下，用世界 X 轴作为局部 X
        if abs(self.normal.z) > 0.999: 
            self.axis_x = Vector((1, 0, 0))
        else:
            # 否则，法线和世界 Z 轴做叉乘，得到水平的局部 X 轴
            self.axis_x = self.normal.cross(world_z).normalized()
            
        # 再次叉乘得到局部 Y 轴
        self.axis_y = self.normal.cross(self.axis_x).normalized()

    def update_from_mouse(self, context, mouse_pos):
        """鼠标悬停时动态侦测场景表面 (Raycast)"""
        if self.is_locked:
            return

        region = context.region
        rv3d = context.region_data
        depsgraph = context.evaluated_depsgraph_get()

        ray_origin = region_2d_to_origin_3d(region, rv3d, mouse_pos)
        ray_vector = region_2d_to_vector_3d(region, rv3d, mouse_pos)

        # 发射射线侦测场景物体
        hit, location, normal, index, obj, matrix = context.scene.ray_cast(
            depsgraph, ray_origin, ray_vector
        )

        if hit:
            # 击中表面，工作平面立刻吸附并对齐法线
            self.set_plane(location, normal)
        else:
            # 没击中任何东西，默认回到世界 XY 地面
            self.set_plane(Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0)))

    def lock(self):
        """锁定工作平面（防止鼠标移开时平面乱跑）"""
        self.is_locked = True

    def release(self):
        """释放工作平面"""
        self.is_locked = False

    def get_3d_point_from_mouse(self, context, mouse_pos):
        """将 2D 鼠标坐标投射到当前锁定的工作平面上"""
        region = context.region
        rv3d = context.region_data

        ray_origin = region_2d_to_origin_3d(region, rv3d, mouse_pos)
        ray_vector = region_2d_to_vector_3d(region, rv3d, mouse_pos)
        
        # 计算射线与平面的精确数学交点
        intersection = intersect_line_plane(
            ray_origin, 
            ray_origin + ray_vector, 
            self.origin, 
            self.normal
        )
        return intersection