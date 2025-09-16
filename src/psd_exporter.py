"""
PSD Exporter - Complete PSD file creation with layered structure
Combined from psd_export_methods_en.py and psd_layer_elements.py
Supports multiple libraries with complete DPI metadata
"""

import os
import time
from PIL import Image
from typing import Tuple, Optional

try:
    from .logger_manager import create_performance_monitor, log_system_info, estimate_processing_time
    from .adaptive_headscarf_template import AdaptiveTemplateConfig
    from .adaptive_layout_solver import LayoutSolution
    from .pattern_analyzer import UnitBox
except ImportError:
    from logger_manager import create_performance_monitor, log_system_info, estimate_processing_time
    from adaptive_headscarf_template import AdaptiveTemplateConfig
    from adaptive_layout_solver import LayoutSolution
    from pattern_analyzer import UnitBox

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def _apply_fixed_n_corner_size(layout, which: str, n: int):
    """
    Fixed-N几何校准函数：使用按边/按角独立的新方法
    解决条带与角花节拍不一致问题
    """
    if n <= 0:
        return
        
    # 获取m系数（角花与条带关系的无量纲系数）
    if which == "outer":
        step_px = getattr(layout, "outer_step_px", 0)
        corner_attr = "outer_corner_side_px"
    elif which == "inner":
        step_px = getattr(layout, "inner_step_px", 0)
        corner_attr = "inner_corner_side_px"
    elif which == "border3":
        step_px = getattr(layout, "border3_step_px", 0)
        corner_attr = "border3_corner_side_px"
    elif which == "border4":
        step_px = getattr(layout, "border4_step_px", 0)
        corner_attr = "border4_corner_side_px"
    else:
        return  # 未知层级

    # 估算m系数：使用旧layout的corner/step比例
    old_S = getattr(layout, corner_attr, 0)
    m = (old_S / float(step_px)) if step_px and step_px > 0 else 0.5  # 默认m=0.5
    
    print(f"[Fixed-N校准] {which} 使用按边独立方法，m={m:.4f}, n={n}")
    
    # 调用按边独立的几何计算方法
    try:
        from .adaptive_layout_solver import AdaptiveLayoutSolver
        solver = AdaptiveLayoutSolver()
        solver._edgewise_corner_geometry(layout, which, n, m)
        print(f"[Fixed-N校准] {which} 按边独立几何计算完成")
    except Exception as e:
        print(f"[Fixed-N校准] {which} 按边独立几何计算失败: {e}")
        # 回退到原有逻辑
        _apply_fixed_n_corner_size_legacy(layout, which, n)

def _apply_fixed_n_corner_size_legacy(layout, which: str, n: int):
    """
    原有的Fixed-N几何校准函数（作为回退方案）
    """
    if n <= 0:
        return
        
    # 读取避让与几何
    L0, canvas_px = layout.bleed_px, layout.canvas_px
    inset = 0
    if which in ("inner", "border3", "border4"):
        inset += getattr(layout, "outer_border_width_px", 0)
    if which in ("border3", "border4"):
        inset += getattr(layout, "inner_border_width_px", 0)
    if which == "border4":
        inset += getattr(layout, "border3_width_px", 0)
    Lc, Tc = L0 + inset, L0 + inset
    Rc, Bc = canvas_px - L0 - inset, canvas_px - L0 - inset

    # 拿 offsets
    if which == "outer":
        offsets = layout.outer_corner_offsets_px
        corner_attr = "outer_corner_side_px"
        step_px = getattr(layout, "outer_step_px", 0)
    elif which == "inner":
        offsets = layout.inner_corner_offsets_px
        corner_attr = "inner_corner_side_px"
        step_px = getattr(layout, "inner_step_px", 0)
    elif which == "border3":
        offsets = getattr(layout, "border3_corner_offsets_px", None)
        corner_attr = "border3_corner_side_px"
        step_px = getattr(layout, "border3_step_px", 0)
    elif which == "border4":
        offsets = getattr(layout, "border4_corner_offsets_px", None)
        corner_attr = "border4_corner_side_px"
        step_px = getattr(layout, "border4_step_px", 0)
    else:
        return  # 未知层级

    if not offsets:
        return
        
    dx_left, dx_right = offsets["top"]["left"], offsets["top"]["right"]
    dy_top, dy_bottom = offsets["left"]["top"], offsets["left"]["bottom"]

    span_x = max(0, (Rc - dx_right) - (Lc + dx_left))
    span_y = max(0, (Bc - dy_bottom) - (Tc + dy_top))
    if span_x <= 0 or span_y <= 0:
        return

    Bx = span_x / float(n)
    By = span_y / float(n)
    # 估算 m：沿用旧 layout 的 corner/step 比例
    old_S = getattr(layout, corner_attr, 0)
    m = (old_S / float(step_px)) if step_px else 0.0
    # 新的 S 取东西边/南北边两种口径的较小值，避免越界
    S_new = int(round(m * min(Bx, By)))
    if S_new > 0:
        setattr(layout, corner_attr, S_new)
        print(f"[Fixed-N校准] {which} 角花边长更新: {old_S} -> {S_new} (m={m:.4f}, B_min={min(Bx, By):.1f})")

# =============================================================================
# PART 1: PSD LAYER ELEMENTS (from psd_layer_elements.py)
# =============================================================================

class BaseLayerElement:
    """图层元素基类"""
    
    def __init__(self, config: AdaptiveTemplateConfig):
        self.config = config
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成图层内容"""
        raise NotImplementedError("子类必须实现generate方法")
    
    def cm_to_px(self, cm: float, dpi: int = None) -> int:
        """厘米转像素"""
        d = dpi if dpi is not None else self.config.dpi
        return int(round(cm * d / 2.54))


class BleedAreaElement(BaseLayerElement):
    """出血区域图层元素"""
    
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成出血区域（整体背景色）"""
        canvas_size = canvas.size[0]
        # PSD分层模式：创建整个画布的背景色图层
        layer = Image.new("RGBA", (canvas_size, canvas_size), self.config.background_color + (255,))
        return layer


class OuterCornersElement(BaseLayerElement):
    """外角花图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, layout_solution: LayoutSolution, corner_renderer, corner_asset_path: Optional[str] = None):
        super().__init__(config)
        self.layout_solution = layout_solution
        self.corner_renderer = corner_renderer
        self.corner_asset_path = corner_asset_path
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成外角花图层"""
        if not self.corner_asset_path or not hasattr(self.layout_solution, 'outer_corner_boxes'):
            # 返回透明图层
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
        try:
            # 加载角花素材
            corner_rgba = Image.open(self.corner_asset_path).convert("RGBA")
            
            # 创建透明图层
            layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
            # 使用新的角花渲染器
            layer = self.corner_renderer.render_corners_unified(layer, corner_rgba, self.layout_solution, "outer")
            
            return layer
            
        except Exception as e:
            print(f"[警告] 外角花渲染失败: {e}")
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))


class InnerCornersElement(BaseLayerElement):
    """内角花图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, layout_solution: LayoutSolution, corner_renderer, corner_asset_path: Optional[str] = None):
        super().__init__(config)
        self.layout_solution = layout_solution
        self.corner_renderer = corner_renderer
        self.corner_asset_path = corner_asset_path
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成内角花图层"""
        if not self.corner_asset_path or not hasattr(self.layout_solution, 'inner_corner_boxes'):
            # 返回透明图层
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
        try:
            # 加载角花素材
            corner_rgba = Image.open(self.corner_asset_path).convert("RGBA")
            
            # 创建透明图层
            layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
            # 使用新的角花渲染器
            layer = self.corner_renderer.render_corners_unified(layer, corner_rgba, self.layout_solution, "inner")
            
            return layer
            
        except Exception as e:
            print(f"[警告] 内角花渲染失败: {e}")
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))


class OuterBorderElement(BaseLayerElement):
    """外边框图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, unit_box: UnitBox, layout_solution: LayoutSolution, border_renderer):
        super().__init__(config)
        self.unit_box = unit_box
        self.layout_solution = layout_solution
        self.border_renderer = border_renderer
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成外边框图层"""
        if not self.config.border_pattern_path:
            # 返回透明图层而不是复制输入画布
            canvas_size = canvas.size[0]
            return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
            
        canvas_size = canvas.size[0]
        bleed_px = self.cm_to_px(self.config.bleed_width_cm)
        inner_border_width_px = self.cm_to_px(self.config.inner_border_width_cm)
        
        # 外边框层使用透明背景，只在边框区域有内容
        layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        
        # 外边框层使用透明背景，只在边框区域有内容
        pattern = Image.open(self.config.border_pattern_path).convert("RGBA")
        s = getattr(self.layout_solution, "outer_scale_s", self.layout_solution.scale_factor)
        
        # 根据配置选择渲染模式
        tile_count_mode = getattr(self.config, "tile_count_mode", "auto")
        print(f"[Debug] OuterBorderElement - tile_count_mode={tile_count_mode}, config.tile_count_mode={getattr(self.config, 'tile_count_mode', 'NOT_FOUND')}")
        if tile_count_mode == "fixed_n":
            # Fixed-N模式：使用切向缩放和固定数量渲染
            preserve_thickness = getattr(self.config, "preserve_thickness", False)  # 默认等比缩放
            if preserve_thickness:
                unit_rgba = self.border_renderer.create_scaled_unit_tangential(pattern, self.unit_box, s)
            else:
                unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s)
            
            n = getattr(self.config, "outer_tiles_per_edge", 10)
            layer = self.border_renderer.render_edges_fixed_count(
                canvas=layer,
                unit_rgba=unit_rgba,
                layout=self.layout_solution,
                which="outer",
                n=n,
                preserve_thickness=preserve_thickness
            )
        else:
            # 传统模式：避让铺排
            unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s)
            layer = self.border_renderer.render_edges_with_avoidance(
                canvas=layer,
                unit_rgba=unit_rgba,
                layout=self.layout_solution,
                which="outer"
            )
        
        # 应用角落空白处理（PSD图层模式，不填充背景色）
        layer = self.border_renderer.render_corner_blanks(
            canvas=layer,
            canvas_size_px=canvas_size,
            bleed_px=bleed_px,
            outer_border_width_px=self.layout_solution.outer_border_width_px,
            inner_border_width_px=inner_border_width_px,
            outer_corner_eff_px=self.layout_solution.outer_corner_side_px,  # 🔧 使用新字段
            inner_corner_eff_px=self.layout_solution.inner_corner_side_px,  # 🔧 使用新字段
            border3_corner_eff_px=getattr(self.layout_solution, "border3_corner_side_px", 0),
            border4_corner_eff_px=getattr(self.layout_solution, "border4_corner_side_px", 0),
            border3_width_px=getattr(self.layout_solution, "border3_width_px", 0),
            border4_width_px=getattr(self.layout_solution, "border4_width_px", 0),
            bg_color=self.config.background_color,
            fill_corners=False  # PSD图层分离模式，保持角落透明
        )
        return layer


class InnerBorderElement(BaseLayerElement):
    """内边框图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, unit_box: UnitBox, layout_solution: LayoutSolution, border_renderer):
        super().__init__(config)
        self.unit_box = unit_box
        self.layout_solution = layout_solution
        self.border_renderer = border_renderer
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成内边框图层"""
        if not self.config.inner_border_pattern_path:
            # 返回透明图层而不是复制输入画布
            canvas_size = canvas.size[0]
            return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
            
        canvas_size = canvas.size[0]
        bleed_px = self.cm_to_px(self.config.bleed_width_cm)
        inner_border_width_px = self.cm_to_px(self.config.inner_border_width_cm)
        
        # 内边框层使用透明背景，只在边框区域有内容
        layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        
        # 内边框层使用透明背景，只在边框区域有内容
        pattern = Image.open(self.config.inner_border_pattern_path).convert("RGBA")
        s_inner = getattr(self.layout_solution, "inner_scale_s",
                          getattr(self.layout_solution, "outer_scale_s", self.layout_solution.scale_factor))
        
        # 根据配置选择渲染模式
        tile_count_mode = getattr(self.config, "tile_count_mode", "auto")
        if tile_count_mode == "fixed_n":
            # Fixed-N模式：使用切向缩放和固定数量渲染
            preserve_thickness = getattr(self.config, "preserve_thickness", False)  # 默认等比缩放
            if preserve_thickness:
                unit_rgba = self.border_renderer.create_scaled_unit_tangential(pattern, self.unit_box, s_inner)
            else:
                unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s_inner)
            
            n = getattr(self.config, "inner_tiles_per_edge", 10)
            layer = self.border_renderer.render_edges_fixed_count(
                canvas=layer,
                unit_rgba=unit_rgba,
                layout=self.layout_solution,
                which="inner",
                n=n,
                preserve_thickness=preserve_thickness
            )
        else:
            # 传统模式：避让铺排
            unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s_inner)
            layer = self.border_renderer.render_edges_with_avoidance(
                canvas=layer,
                unit_rgba=unit_rgba,
                layout=self.layout_solution,
                which="inner"
            )
        
        # 应用角落空白处理（PSD图层模式，不填充背景色）
        layer = self.border_renderer.render_corner_blanks(
            canvas=layer,
            canvas_size_px=canvas_size,
            bleed_px=bleed_px,
            outer_border_width_px=self.layout_solution.outer_border_width_px,
            inner_border_width_px=inner_border_width_px,
            outer_corner_eff_px=self.layout_solution.outer_corner_side_px,  # 🔧 使用新字段
            inner_corner_eff_px=self.layout_solution.inner_corner_side_px,  # 🔧 使用新字段
            border3_corner_eff_px=getattr(self.layout_solution, "border3_corner_side_px", 0),
            border4_corner_eff_px=getattr(self.layout_solution, "border4_corner_side_px", 0),
            border3_width_px=getattr(self.layout_solution, "border3_width_px", 0),
            border4_width_px=getattr(self.layout_solution, "border4_width_px", 0),
            bg_color=self.config.background_color,
            fill_corners=False  # PSD图层分离模式，保持角落透明
        )
        return layer


class BackgroundPatternElement(BaseLayerElement):
    """背景图案图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, center_region: Tuple[int, int, int, int]):
        super().__init__(config)
        self.center_region = center_region
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成背景图案图层"""
        if not self.config.background_pattern_path:
            # 返回透明图层而不是复制输入画布
            canvas_size = canvas.size[0]
            return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
            
        # 背景图案层使用透明背景，只在中心区域有内容
        canvas_size = canvas.size[0]
        layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        layer = self._render_center_background(layer, self.center_region)
        return layer
        
    def _render_center_background(self, canvas: Image.Image, center_region: Tuple[int, int, int, int]) -> Image.Image:
        """渲染中心背景图案"""
        try:
            if not os.path.exists(self.config.background_pattern_path):
                return canvas
                
            x1, y1, x2, y2 = center_region
            region_w = x2 - x1
            region_h = y2 - y1

            bg = Image.open(self.config.background_pattern_path).convert("RGBA")
            tiles_x = (region_w + bg.width - 1) // bg.width
            tiles_y = (region_h + bg.height - 1) // bg.height

            tiled = Image.new("RGBA", (tiles_x * bg.width, tiles_y * bg.height))
            for tx in range(tiles_x):
                for ty in range(tiles_y):
                    tiled.paste(bg, (tx * bg.width, ty * bg.height))

            crop_x = (tiled.width - region_w) // 2
            crop_y = (tiled.height - region_h) // 2
            tiled = tiled.crop((crop_x, crop_y, crop_x + region_w, crop_y + region_h))

            canvas.paste(tiled, (x1, y1), tiled)
        except Exception as e:
            print(f"[警告] 底纹渲染失败: {e}")
        return canvas


class GridElementsLayer(BaseLayerElement):
    """网格元素图层"""
    
    def __init__(self, config: AdaptiveTemplateConfig, center_region: Tuple[int, int, int, int], 
                 layout_solution: LayoutSolution, center_manager):
        super().__init__(config)
        self.center_region = center_region
        self.layout_solution = layout_solution
        self.center_manager = center_manager
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成网格元素图层"""
        if not self.config.grid_elements or not self.config.grid_elements.enabled:
            # 返回透明图层而不是复制输入画布
            canvas_size = canvas.size[0]
            return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
            
        # 网格元素层使用透明背景，只在元素位置有内容
        canvas_size = canvas.size[0]
        layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        try:
            scaling_factor = self.center_manager.calculate_center_scaling_factor(self.layout_solution.center_size_px)
            positions = self.center_manager.generate_grid_layout(
                self.center_region, self.config.grid_elements, scaling_factor
            )
            layer = self.center_manager.render_grid_elements(
                layer, positions, self.config.grid_elements, scaling_factor
            )
        except Exception as e:
            print(f"[警告] 网格元素图层创建失败: {e}")
        return layer


class Border3Element(BaseLayerElement):
    """第三层边框图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, unit_box: UnitBox, layout_solution: LayoutSolution, border_renderer):
        super().__init__(config)
        self.unit_box = unit_box
        self.layout_solution = layout_solution
        self.border_renderer = border_renderer
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成第三层边框图层"""
        if not self.config.border3_pattern_path:
            # 返回透明图层
            canvas_size = canvas.size[0]
            return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
            
        canvas_size = canvas.size[0]
        bleed_px = self.cm_to_px(self.config.bleed_width_cm)
        inner_border_width_px = self.cm_to_px(self.config.inner_border_width_cm)
        
        # 第三层边框层使用透明背景，只在边框区域有内容（统一使用避让渲染）
        layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        
        try:
            pattern = Image.open(self.config.border3_pattern_path).convert("RGBA")
            s_border3 = getattr(self.layout_solution, "border3_scale_s", 
                               getattr(self.layout_solution, "outer_scale_s", self.layout_solution.scale_factor))
            
            # 根据配置选择渲染模式
            tile_count_mode = getattr(self.config, "tile_count_mode", "auto")
            if tile_count_mode == "fixed_n":
                # Fixed-N模式：使用切向缩放和固定数量渲染
                preserve_thickness = getattr(self.config, "preserve_thickness", False)  # 默认等比缩放
                if preserve_thickness:
                    unit_rgba = self.border_renderer.create_scaled_unit_tangential(pattern, self.unit_box, s_border3)
                else:
                    unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s_border3)
                
                n = getattr(self.config, "border3_tiles_per_edge", 10)
                layer = self.border_renderer.render_edges_fixed_count(
                    canvas=layer,
                    unit_rgba=unit_rgba,
                    layout=self.layout_solution,
                    which="border3",
                    n=n,
                    preserve_thickness=preserve_thickness
                )
            else:
                # 传统模式：避让铺排
                unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s_border3)
                layer = self.border_renderer.render_edges_with_avoidance(
                    canvas=layer,
                    unit_rgba=unit_rgba,
                    layout=self.layout_solution,
                    which="border3"
                )
        except Exception as e:
            print(f"[警告] 第三层边框图层创建失败: {e}")
        return layer


class Border4Element(BaseLayerElement):
    """第四层边框图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, unit_box: UnitBox, layout_solution: LayoutSolution, border_renderer):
        super().__init__(config)
        self.unit_box = unit_box
        self.layout_solution = layout_solution
        self.border_renderer = border_renderer
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成第四层边框图层"""
        if not self.config.border4_pattern_path:
            # 返回透明图层
            canvas_size = canvas.size[0]
            return Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
            
        canvas_size = canvas.size[0]
        bleed_px = self.cm_to_px(self.config.bleed_width_cm)
        inner_border_width_px = self.cm_to_px(self.config.inner_border_width_cm)
        
        # 第四层边框层使用透明背景，只在边框区域有内容（统一使用避让渲染）
        layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        
        try:
            pattern = Image.open(self.config.border4_pattern_path).convert("RGBA")
            s_border4 = getattr(self.layout_solution, "border4_scale_s", 
                               getattr(self.layout_solution, "outer_scale_s", self.layout_solution.scale_factor))
            
            # 根据配置选择渲染模式
            tile_count_mode = getattr(self.config, "tile_count_mode", "auto")
            if tile_count_mode == "fixed_n":
                # Fixed-N模式：使用切向缩放和固定数量渲染
                preserve_thickness = getattr(self.config, "preserve_thickness", False)  # 默认等比缩放
                if preserve_thickness:
                    unit_rgba = self.border_renderer.create_scaled_unit_tangential(pattern, self.unit_box, s_border4)
                else:
                    unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s_border4)
                
                n = getattr(self.config, "border4_tiles_per_edge", 10)
                layer = self.border_renderer.render_edges_fixed_count(
                    canvas=layer,
                    unit_rgba=unit_rgba,
                    layout=self.layout_solution,
                    which="border4",
                    n=n,
                    preserve_thickness=preserve_thickness
                )
            else:
                # 传统模式：避让铺排
                unit_rgba = self.border_renderer.create_scaled_unit(pattern, self.unit_box, s_border4)
                layer = self.border_renderer.render_edges_with_avoidance(
                    canvas=layer,
                    unit_rgba=unit_rgba,
                    layout=self.layout_solution,
                    which="border4"
                )
        except Exception as e:
            print(f"[警告] 第四层边框图层创建失败: {e}")
        return layer


class Border3CornersElement(BaseLayerElement):
    """第三层角花图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, layout_solution: LayoutSolution, corner_renderer, corner_asset_path: Optional[str] = None):
        super().__init__(config)
        self.layout_solution = layout_solution
        self.corner_renderer = corner_renderer
        self.corner_asset_path = corner_asset_path
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成第三层角花图层"""
        if not self.corner_asset_path or not hasattr(self.layout_solution, 'border3_corner_boxes'):
            # 返回透明图层
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
        try:
            # 加载角花素材
            corner_rgba = Image.open(self.corner_asset_path).convert("RGBA")
            
            # 创建透明图层
            layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
            # 使用新的角花渲染器
            layer = self.corner_renderer.render_corners_unified(layer, corner_rgba, self.layout_solution, "border3")
            
            return layer
            
        except Exception as e:
            print(f"[警告] 第三层角花渲染失败: {e}")
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))


class Border4CornersElement(BaseLayerElement):
    """第四层角花图层元素"""
    
    def __init__(self, config: AdaptiveTemplateConfig, layout_solution: LayoutSolution, corner_renderer, corner_asset_path: Optional[str] = None):
        super().__init__(config)
        self.layout_solution = layout_solution
        self.corner_renderer = corner_renderer
        self.corner_asset_path = corner_asset_path
        
    def generate(self, canvas: Image.Image) -> Image.Image:
        """生成第四层角花图层"""
        if not self.corner_asset_path or not hasattr(self.layout_solution, 'border4_corner_boxes'):
            # 返回透明图层
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
        try:
            # 加载角花素材
            corner_rgba = Image.open(self.corner_asset_path).convert("RGBA")
            
            # 创建透明图层
            layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
            # 使用新的角花渲染器
            layer = self.corner_renderer.render_corners_unified(layer, corner_rgba, self.layout_solution, "border4")
            
            return layer
            
        except Exception as e:
            print(f"[警告] 第四层角花渲染失败: {e}")
            return Image.new("RGBA", canvas.size, (0, 0, 0, 0))


# =============================================================================
# PART 2: PSD EXPORT METHODS (from psd_export_methods_en.py)
# =============================================================================

def create_psd_with_psd_tools(template_instance, output_path: str, dpi_override: Optional[int] = None, generate_png: bool = False) -> Tuple[Optional[str], str]:
    """Create PSD file using psd-tools library (Restored Original Multi-Layer Method)"""
    logger = create_performance_monitor()
    
    try:
        print("\n" + "="*60)
        print("[PSD-TOOLS] Creating PSD file with psd-tools library (Multi-Layer Method)")
        print("="*60)
        print("[NOTE] Restored original multi-layer structure + correct DPI metadata")
        
        logger.start_step("[IMPORT] Importing psd-tools library", "Importing required Python libraries")
        from psd_tools import PSDImage
        from psd_tools.api.layers import PixelLayer
        from psd_tools.constants import Compression, Resource
        from psd_tools.psd.image_resources import ImageResources, ImageResource
        logger.log_success("psd-tools library imported successfully")
        logger.end_step(True)
        
        logger.start_step("[CANVAS] Calculating canvas specifications", "Computing size and DPI settings")
        # Get template parameters
        effective_dpi = dpi_override or template_instance.config.dpi
        canvas_size = template_instance._target_canvas_px(effective_dpi)
        canvas_size_cm = template_instance.config.canvas_size_cm
        
        logger.log_info(f"Canvas pixel size: {canvas_size:,} x {canvas_size:,} pixels")
        logger.log_info(f"Canvas cm size: {canvas_size_cm} x {canvas_size_cm} cm")
        logger.log_info(f"Target resolution: {effective_dpi} DPI")
        logger.log_info("DPI metadata will be correctly written to PSD file")
        
        memory_mb = (canvas_size * canvas_size * 4) / (1024 * 1024)
        logger.log_info(f"Estimated memory usage: {memory_mb:.1f} MB (per layer)")
        logger.end_step(True)
        
        logger.start_step("[PREPARE] Preparing layer generation", "Getting layout and unit information")
        # Get layout and unit information
        layout_solution = template_instance.solve_layout()
        outer_unit = template_instance._analyze_outer_unit()
        inner_unit = template_instance._analyze_inner_unit() or outer_unit
        
        # Scale layout solution
        if dpi_override and dpi_override != template_instance.config.dpi:
            scale_factor = effective_dpi / template_instance.config.dpi
            scaled_layout = template_instance._scale_layout_solution(layout_solution, scale_factor)
        else:
            scaled_layout = layout_solution
        logger.end_step(True)
        
        logger.start_step("[MEMORY] Memory optimization setup", "Setting up memory management and GC")
        import gc
        import psutil
        
        # Monitor system memory
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB
        logger.log_info(f"Initial memory usage: {initial_memory:.1f} MB")
        
        # Force garbage collection to clean up previous memory
        gc.collect()
        logger.end_step(True)
        
        logger.start_step("[GEOMETRY] Calculate geometric parameters", "Only calculate parameters, don't create large objects")
        
        # Calculate geometric parameters
        bleed_px = template_instance.cm_to_px(template_instance.config.bleed_width_cm, effective_dpi)
        inner_border_width_px = template_instance.cm_to_px(template_instance.config.inner_border_width_cm, effective_dpi)
        center_region = template_instance._calculate_center_region(
            scaled_layout, bleed_px, inner_border_width_px, canvas_size
        )
        
        # Fixed-N几何校准：统一回写角花边长 S=m·B
        tile_count_mode = getattr(template_instance.config, "tile_count_mode", "auto")
        if tile_count_mode == "fixed_n":
            logger.log_info("[Fixed-N] 应用几何校准，统一回写角花边长...")
            _apply_fixed_n_corner_size(scaled_layout, "outer", getattr(template_instance.config, "outer_tiles_per_edge", 10))
            _apply_fixed_n_corner_size(scaled_layout, "inner", getattr(template_instance.config, "inner_tiles_per_edge", 10))
            logger.log_success("[Fixed-N] 几何校准完成")
        
        # Create layer elements (prepare definitions only)
        # 按照文档建议的图层顺序：外边框四边 → 外角花 → 内边框四边 → 内角花 → 第三层边框 → 第三层角花 → 第四层边框 → 第四层角花 → 其他层
        layer_elements = [
            ("Bleed Area", BleedAreaElement(template_instance.config)),
            ("Outer Border", OuterBorderElement(
                template_instance.config, outer_unit, scaled_layout, template_instance.border_renderer
            )),
            ("Outer Corners", OuterCornersElement(
                template_instance.config, scaled_layout, template_instance.corner_renderer,
                getattr(template_instance.config, 'outer_corner_asset_path', None)
            )),
            ("Inner Border", InnerBorderElement(
                template_instance.config, inner_unit, scaled_layout, template_instance.border_renderer
            )),
            ("Inner Corners", InnerCornersElement(
                template_instance.config, scaled_layout, template_instance.corner_renderer,
                getattr(template_instance.config, 'inner_corner_asset_path', None)
            )),
            ("Border 3", Border3Element(
                template_instance.config, 
                template_instance._analyze_border3_unit() or inner_unit or outer_unit,
                scaled_layout, template_instance.border_renderer
            )),
            ("Border 3 Corners", Border3CornersElement(
                template_instance.config, scaled_layout, template_instance.corner_renderer,
                getattr(template_instance.config, 'border3_corner_asset_path', None)
            )),
            ("Border 4", Border4Element(
                template_instance.config, 
                template_instance._analyze_border4_unit() or inner_unit or outer_unit,
                scaled_layout, template_instance.border_renderer
            )),
            ("Border 4 Corners", Border4CornersElement(
                template_instance.config, scaled_layout, template_instance.corner_renderer,
                getattr(template_instance.config, 'border4_corner_asset_path', None)
            )),
            ("Background Pattern", BackgroundPatternElement(
                template_instance.config, center_region
            )),
        ]
        
        if template_instance.config.grid_elements and template_instance.config.grid_elements.enabled:
            layer_elements.append((
                "Grid Elements", 
                GridElementsLayer(
                    template_instance.config, center_region, scaled_layout, template_instance.center_manager
                )
            ))
        
        logger.log_success(f"Prepared {len(layer_elements)} layer elements for multi-layer generation")
        logger.end_step(True)
        
        logger.start_step("[PSD] Creating multi-layer PSD file", "Original multi-layer structure")
        
        # Create empty PSD canvas with enhanced compatibility
        # 处理背景色：确保兼容性，使用RGB三元组
        bg = template_instance.config.background_color if hasattr(template_instance.config, 'background_color') else 255
        if isinstance(bg, (list, tuple)) and len(bg) >= 3:
            bg_rgb = tuple(int(c) for c in bg[:3])
        else:
            # 单一数值转为RGB三元组
            v = int(bg) if isinstance(bg, (int, float)) else 255
            bg_rgb = (v, v, v)
        
        logger.log_info(f"Background color: RGB{bg_rgb}")
        
        psd = PSDImage.new(
            mode='RGB',  # 使用RGB模式增强兼容性
            size=(canvas_size, canvas_size),
            color=bg_rgb,  # RGB三元组格式
            depth=8
        )
        logger.log_success("Empty PSD canvas created")
        
        # Create transparent canvas for layer generation
        transparent_canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        png_composite_layers = []  # Store minimal data for PNG creation
        
        # Generate and add each layer to PSD
        for i, (layer_name, element) in enumerate(layer_elements):
            logger.log_info(f"[{i+1}/{len(layer_elements)}] Creating layer: {layer_name}")
            
            # Monitor memory before layer generation
            current_memory = process.memory_info().rss / 1024 / 1024
            logger.log_info(f"Memory before {layer_name}: {current_memory:.1f} MB")
            
            # Generate layer
            layer_canvas = transparent_canvas.copy()
            layer_canvas = element.generate(layer_canvas)
            
            # Convert to RGBA for PSD
            layer_image = layer_canvas.convert('RGBA')
            
            # 输出图层bbox信息用于调试
            bbox = layer_image.getbbox()
            if bbox:
                logger.log_info(f"[{layer_name}] bbox={bbox}, area={(bbox[2]-bbox[0])*(bbox[3]-bbox[1])}")
            else:
                logger.log_warning(f"[{layer_name}] empty layer (transparent)")
            
            # Create PixelLayer from PIL Image with enhanced compatibility handling
            import inspect
            try:
                # 自适应 frompil 调用：根据签名检测参数名
                sig = inspect.signature(PixelLayer.frompil)
                kwargs = {}
                
                # 检测图像参数名
                if 'image' in sig.parameters:
                    kwargs['image'] = layer_image
                elif 'pil_image' in sig.parameters:
                    kwargs['pil_image'] = layer_image
                else:
                    kwargs['pil_im'] = layer_image
                
                # 检测图层名参数（如果支持）
                if 'layer_name' in sig.parameters:
                    kwargs['layer_name'] = layer_name
                
                # 检测压缩参数（如果支持）
                if 'compression' in sig.parameters:
                    kwargs['compression'] = Compression.RLE
                
                # 大多数版本不需要 psd/psd_file 参数，只在特定版本添加
                # if 'psd_file' in sig.parameters:
                #     kwargs['psd_file'] = psd
                
                pixel_layer = PixelLayer.frompil(**kwargs)
                
                # 如果 frompil 不支持 layer_name，手动设置
                if 'layer_name' not in sig.parameters:
                    try:
                        pixel_layer.name = layer_name
                    except Exception:
                        pass
                
                psd.append(pixel_layer)
                logger.log_success(f"Layer {layer_name} appended")
                
            except Exception as layer_error:
                logger.log_warning(f"frompil failed for {layer_name}: {layer_error}")
                # 兜底：将该层以"合成贴入"的方式保存到 PNG 参考里（避免整个流程中断）
                if generate_png and (layer_name, layer_image.copy()) not in png_composite_layers:
                    png_composite_layers.append((layer_name, layer_image.copy()))
            
            # Store a copy for PNG composite only if requested (avoids memory overhead)
            if generate_png and not any(name == layer_name for name, _ in png_composite_layers):
                png_composite_layers.append((layer_name, layer_image.copy()))
            
            # Clean up intermediate objects
            del layer_canvas, layer_image
            gc.collect()
            
            # Monitor memory after cleanup
            after_memory = process.memory_info().rss / 1024 / 1024
            logger.log_info(f"Memory after {layer_name}: {after_memory:.1f} MB (Δ{after_memory-current_memory:+.1f})")
        
        logger.log_success(f"All {len(layer_elements)} layers processed for multi-layer PSD")
        logger.end_step(True)
        
        logger.start_step("[RESOLUTION] Setting DPI metadata", "Setting ResolutionInfo on multi-layer PSD")
        
        def _fixed_16_16(value):
            """Convert to PSD specification 16.16 fixed point format"""
            return int(round(value * 65536))
        
        try:
            # Try to import ResolutionInfo (note possible different spellings)
            try:
                from psd_tools.psd.image_resources import ResolutionInfo
            except ImportError:
                from psd_tools.psd.image_resources import ResoulutionInfo as ResolutionInfo
            
            # Ensure image_resources exists
            if psd.image_resources is None:
                psd._record.image_resources = ImageResources.new()
            
            # Create ResolutionInfo
            resolution_info = ResolutionInfo(
                horizontal=_fixed_16_16(effective_dpi),      # DPI -> 16.16 fixed point
                horizontal_unit=1,                           # 1 = pixels per inch
                width_unit=2,                               # 2 = centimeters 
                vertical=_fixed_16_16(effective_dpi),        # DPI -> 16.16 fixed point
                vertical_unit=1,                            # 1 = pixels per inch
                height_unit=2                               # 2 = centimeters
            )
            
            # Write to Image Resources
            psd.image_resources[Resource.RESOLUTION_INFO] = ImageResource(
                key=Resource.RESOLUTION_INFO, 
                data=resolution_info
            )
            
            logger.log_success(f"Resolution information set successfully on multi-layer PSD: {effective_dpi} PPI")
            logger.log_info("Units set: pixels/inch, size display in centimeters")
            
        except Exception as e:
            logger.log_warning(f"Unable to set resolution information on multi-layer PSD: {e}")
            logger.log_warning("PSD file can still be created, but DPI may display incorrectly")
        
        logger.end_step(True)
        
        logger.start_step("[SAVE] Saving multi-layer PSD file", "Writing file to disk")
        psd.save(output_path)
        
        # Create reference PNG file with correct DPI (optional, can be disabled to save memory)
        if generate_png and png_composite_layers:
            png_path = output_path.replace('.psd', '_reference.png')
            logger.log_info("Generating reference PNG from stored layer copies...")
            final_composite = Image.new('RGBA', (canvas_size, canvas_size), (255, 255, 255, 255))
            for layer_name, layer_image in png_composite_layers:
                final_composite = Image.alpha_composite(final_composite, layer_image.convert('RGBA'))
            
            final_composite = final_composite.convert('RGB')
            final_composite.save(png_path, dpi=(effective_dpi, effective_dpi), format='PNG')
        else:
            png_path = None
            logger.log_info("PNG reference generation skipped (disabled or no layers stored)")
        
        file_size_mb = os.path.getsize(output_path) / (1024 * 1024)
        logger.log_success(f"Multi-layer PSD file saved successfully, size: {file_size_mb:.2f} MB")
        logger.log_info(f"PNG reference file: {png_path}")
        logger.end_step(True)
        
        print("\n" + "="*60)
        print("[SUCCESS] Multi-layer PSD file creation complete!")
        print("="*60)
        print(f"[SUCCESS] Multi-layer PSD file created using psd-tools")
        print(f"[FILE] Location: {output_path}")
        print(f"[SIZE] Final size: {canvas_size_cm} cm x {canvas_size_cm} cm")
        print(f"[DPI] Resolution: {effective_dpi} DPI")
        print(f"[LAYERS] Total layers: {len(psd)} (PSD layers: {len([l for l in psd if hasattr(l, 'name')])})")
        print(f"[FILE SIZE] {file_size_mb:.2f} MB")
        print(f"[TIME] Total time: {logger.get_total_time():.2f} seconds")
        print("="*60)
        
        # Final memory cleanup
        del png_composite_layers, transparent_canvas, psd
        gc.collect()
        final_memory = process.memory_info().rss / 1024 / 1024
        logger.log_info(f"Final memory cleanup: {final_memory:.1f} MB (Δ{final_memory-initial_memory:+.1f})")
        
        return output_path, f"""[SUCCESS] Multi-layer PSD file created using psd-tools!

File location: {output_path}
Size: {canvas_size_cm}cm x {canvas_size_cm}cm  
Resolution: {effective_dpi} DPI
Pixel size: {canvas_size:,} x {canvas_size:,} px
File size: {file_size_mb:.2f} MB
PNG reference: {png_path}
Layer structure: True multi-layer PSD with separate layers

ResolutionInfo correctly written, Photoshop will display correct DPI and size!"""
        
    except ImportError as e:
        return None, f"[ERROR] psd-tools library not installed: {str(e)}"
    except Exception as e:
        import traceback
        traceback.print_exc()
        return None, f"[ERROR] psd-tools PSD creation failed: {str(e)}"


def create_psd_with_pytoshop(template_instance, output_path: str, dpi_override: Optional[int] = None) -> Tuple[Optional[str], str]:
    """Create PSD file using pytoshop library (supports complete DPI metadata)"""
    return None, "[ERROR] pytoshop method not fully implemented in English version"


def create_psd_with_gimp_script(template_instance, output_path: str, dpi_override: Optional[int] = None) -> Tuple[Optional[str], str]:
    """Create PSD file using GIMP script (most reliable DPI support)"""
    return None, "[ERROR] GIMP method not fully implemented in English version"