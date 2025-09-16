"""
CornerRenderer - 角花渲染器
支持角花素材的加载、裁剪、缩放、旋转和渲染
"""

from PIL import Image, ImageDraw
from typing import Tuple, Optional, List, Literal
import os
import math

try:
    from .adaptive_layout_solver import LayoutSolution
    from .logger_manager import get_module_logger
except ImportError:
    from adaptive_layout_solver import LayoutSolution
    from logger_manager import get_module_logger


class CornerRenderer:
    """角花渲染器"""
    
    def __init__(self):
        self.logger = get_module_logger('corner')
        
    def cm_to_px(self, cm: float, dpi: int = 300) -> int:
        """将厘米转换为像素"""
        return int(round(cm * dpi / 2.54))

    def render_corners_unified(self, canvas: Image.Image, corner_rgba: Image.Image, layout, which: str = "outer") -> Image.Image:
        """
        角花统一渲染（TL、TR、BR、BL）。关键点：
        - B 来源：优先 *_B_actual_per_edge_px（条带渲染阶段基于 L/n 写回的“真实步长”），
        若没有则回退 *_B_per_edge_px，再退 step_px。
        - bw（厚度）来源：优先 *_bw_per_edge_px，其次 *_edge_bw_px / *_border_width_px。
        - S 的来源：优先 *_S_per_corner_px（边独立），否则 *_corner_side_px（统一）。
        - L 形遮罩：按角位取相邻两边的厚度绘制，镜像/旋转的素材都能裁对。
        - 锚点：角花默认“填满角框”对齐（_anchor_fill_box），保证与条带无缝拼接。
        """
        # ---- 角框 ----
        corner_boxes: Dict[str, Tuple[int, int, int, int]] = getattr(layout, f"{which}_corner_boxes", None)
        if not corner_boxes:
            self.logger.warning(f"[Corner] {which}: 缺少 corner_boxes，跳过角花渲染")
            return canvas

        # ---- 步长 B：优先使用条带写回的“实际在用”值 ----
        B_map = (getattr(layout, f"{which}_B_actual_per_edge_px", None)
                or getattr(layout, f"{which}_B_per_edge_px", None) or {})
        step_px = int(getattr(layout, f"{which}_step_px", 0) or 0)
        if not B_map:
            B_map = {k: step_px for k in ("top", "bottom", "left", "right")}
            B_src = "step_px"
        elif getattr(layout, f"{which}_B_actual_per_edge_px", None):
            B_src = "B_actual"
        else:
            B_src = "B"

        # ---- 厚度 bw ----
        bw_map = (getattr(layout, f"{which}_bw_per_edge_px", None) or {})
        if not bw_map:
            # 允许两种命名：*_edge_bw_px（每边）、*_border_width_px（统一）
            bw_each = getattr(layout, f"{which}_edge_bw_px", None)
            bw_one = getattr(layout, f"{which}_border_width_px", None)
            if isinstance(bw_each, dict) and bw_each:
                bw_map = {k: int(bw_each.get(k, 0) or 0) for k in ("top", "bottom", "left", "right")}
            else:
                bw = int(bw_one or 0)
                bw_map = {k: bw for k in ("top", "bottom", "left", "right")}

        # ---- S（角花边长）----
        S_per_corner = getattr(layout, f"{which}_S_per_corner_px", None) or {}
        S_unified = int(getattr(layout, f"{which}_corner_side_px", 0) or 0)

        # 估计 m（几何比例）：m = S / B，供日志使用
        # 用相邻两边 B 的最小值作为 B_min
        B_vals = [float(v) for v in B_map.values() if v]
        B_min = min(B_vals) if B_vals else float(step_px or 1)
        m_estimate = (S_unified / B_min) if (S_unified and B_min) else None

        # ---- 逐角渲染 ----
        order = ("TL", "TR", "BR", "BL")
        for c in order:
            box = corner_boxes.get(c)
            if not box:
                continue

            # 该角最终的边长
            S = int(S_per_corner.get(c, 0) or S_unified or 0)
            if S <= 0:
                continue

            # 等比缩放角花素材为 S×S，并按需要旋转
            corner_img = corner_rgba.resize((S, S), resample=Image.LANCZOS)
            rot_map = getattr(layout, f"{which}_corner_rotation", None) or {}
            angle = float(rot_map.get(c, 0) or 0.0)
            if abs(angle) > 1e-6:
                # 不扩展画布，保持 S×S
                corner_img = corner_img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(0, 0, 0, 0))

            # L 形遮罩：相邻两边厚度
            if c == "TL":
                bw_h, bw_v = bw_map.get("top", 0), bw_map.get("left", 0)
            elif c == "TR":
                bw_h, bw_v = bw_map.get("top", 0), bw_map.get("right", 0)
            elif c == "BR":
                bw_h, bw_v = bw_map.get("bottom", 0), bw_map.get("right", 0)
            else:  # BL
                bw_h, bw_v = bw_map.get("bottom", 0), bw_map.get("left", 0)

            mask = self._make_L_mask(S, c, bw_h, bw_v)

            # 锚点：角花填满整个角框
            px, py = self._anchor_fill_box(box, S, c)

            # 贴图
            canvas.paste(corner_img, (px, py), mask)

            # 诊断日志
            self.logger.info(
                f"[CornerScale] {which}.{c}  B来源={B_src}, "
                f"B_adj=({B_map.get('top', 0):.1f},{B_map.get('left', 0):.1f}|{B_map.get('bottom', 0):.1f},{B_map.get('right', 0):.1f}), "
                f"bw=({bw_h},{bw_v}), S(final)={S}, m≈{m_estimate:.4f}" if m_estimate else
                f"[CornerScale] {which}.{c}  B来源={B_src}, S(final)={S}"
            )

        return canvas
            


    def _ideal_anchor(self, box: Tuple[int, int, int, int], S: int, corner_name: str) -> Tuple[int, int]:
        """根据角位返回理想锚点（仅用于日志诊断，不改变渲染逻辑）。"""
        x1, y1, x2, y2 = box
        free_x = max(0, (x2 - x1) - S)
        free_y = max(0, (y2 - y1) - S)
        if corner_name == "TL":
            return x1 + free_x, y1 + free_y
        elif corner_name == "TR":
            return x1, y1 + free_y
        elif corner_name == "BR":
            return x1, y1
        elif corner_name == "BL":
            return x1 + free_x, y1
        return x1, y1

    def _anchor_with_border(self, box: Tuple[int, int, int, int], S: int, corner_name: str, bw: int) -> Tuple[int, int]:
        """按边框厚度对齐角花，使其与四边的内边界严丝合缝。
        TL: (x1 + bw,      y1 + bw)
        TR: (x2 - bw - S,  y1 + bw)
        BR: (x2 - bw - S,  y2 - bw - S)
        BL: (x1 + bw,      y2 - bw - S)
        均做夹紧，确保不越界。
        """
        x1, y1, x2, y2 = box
        bw = max(0, int(bw or 0))
        if corner_name == "TL":
            px, py = x1 + bw, y1 + bw
        elif corner_name == "TR":
            px, py = x2 - bw - S, y1 + bw
        elif corner_name == "BR":
            px, py = x2 - bw - S, y2 - bw - S
        elif corner_name == "BL":
            px, py = x1 + bw, y2 - bw - S
        else:
            px, py = x1, y1
        px = max(x1, min(x2 - S, px))
        py = max(y1, min(y2 - S, py))
        return px, py

    def _anchor_mixed(self, box: Tuple[int, int, int, int], S: int, corner_name: str, bw: int) -> Tuple[int, int]:
        """混合锚点：沿边方向对齐角区边界（dx/dy），垂直方向对齐边框内边界（bw）。
        - TL: x=x2-S, y=y1+bw
        - TR: x=x1,   y=y1+bw
        - BR: x=x1,   y=y2-bw-S
        - BL: x=x2-S, y=y2-bw-S
        """
        x1, y1, x2, y2 = box
        bw = max(0, int(bw or 0))
        if corner_name == "TL":
            px, py = x2 - S, y1 + bw
        elif corner_name == "TR":
            px, py = x1, y1 + bw
        elif corner_name == "BR":
            px, py = x1, y2 - bw - S
        elif corner_name == "BL":
            px, py = x2 - S, y2 - bw - S
        else:
            px, py = x1, y1
        px = max(x1, min(x2 - S, px))
        py = max(y1, min(y2 - S, py))
        return px, py

    # 注释：_anchor_with_border保持原始实现，用于Contract-S几何契约
    # _anchor_with_border = _anchor_mixed  # 已删除覆盖，恢复原始按厚度对齐的实现
    
    def _anchor_fill_box(self, box: Tuple[int, int, int, int], S: int, corner_name: str) -> Tuple[int, int]:
        """角花贴满角框锚点：确保角花覆盖整个S×S角框区域，不内推bw
        - TL: (x1, y1)
        - TR: (x2-S, y1)  
        - BR: (x2-S, y2-S)
        - BL: (x1, y2-S)
        
        这样角花会覆盖 [L, L+S]×[T, T+S] 的区域，与条带无缝对接
        """
        x1, y1, x2, y2 = box
        
        if corner_name == "TL":
            return x1, y1
        elif corner_name == "TR":
            return x2 - S, y1
        elif corner_name == "BR":
            return x2 - S, y2 - S
        elif corner_name == "BL":
            return x1, y2 - S
        else:
            return x1, y1

    def _anchor_with_bw_map(self, box: Tuple[int, int, int, int], S: int, corner_name: str, bw_map: dict) -> Tuple[int, int]:
        """按边厚度对齐角花锚点：使角花与各边条带的内边界精确对齐
        - TL: (x1 + left_bw,    y1 + top_bw)
        - TR: (x2 - right_bw - S, y1 + top_bw)
        - BR: (x2 - right_bw - S, y2 - bottom_bw - S)
        - BL: (x1 + left_bw,    y2 - bottom_bw - S)
        """
        x1, y1, x2, y2 = box
        top = int(bw_map.get("top", 0) or 0)
        right = int(bw_map.get("right", 0) or 0)
        bottom = int(bw_map.get("bottom", 0) or 0)
        left = int(bw_map.get("left", 0) or 0)

        if corner_name == "TL":
            px, py = x1 + left, y1 + top
        elif corner_name == "TR":
            px, py = x2 - right - S, y1 + top
        elif corner_name == "BR":
            px, py = x2 - right - S, y2 - bottom - S
        elif corner_name == "BL":
            px, py = x1 + left, y2 - bottom - S
        else:
            px, py = x1, y1

        # 夹紧，防越界
        px = max(x1, min(x2 - S, px))
        py = max(y1, min(y2 - S, py))
        return px, py

# corner_renderer.py
    def _make_L_mask(self, S: int, corner_name: str, bw_h: int, bw_v: int) -> Image.Image:
        """
        生成 L 形遮罩：
        - bw_h：角所在边的水平厚度（top/bottom）
        - bw_v：角所在边的垂直厚度（left/right）
        - 根据 corner_name 决定两条带的位置（不依赖素材本身的镜像/旋转方向）
        """
        bw_h = max(0, int(bw_h or 0))
        bw_v = max(0, int(bw_v or 0))
        bw_h = min(bw_h, S)
        bw_v = min(bw_v, S)

        mask = Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(mask)

        if corner_name == "TL":
            # 顶部水平带 + 左侧竖直带
            if bw_h > 0: d.rectangle([0, 0, S - 1, bw_h - 1], fill=255)
            if bw_v > 0: d.rectangle([0, 0, bw_v - 1, S - 1], fill=255)
        elif corner_name == "TR":
            if bw_h > 0: d.rectangle([0, 0, S - 1, bw_h - 1], fill=255)
            if bw_v > 0: d.rectangle([S - bw_v, 0, S - 1, S - 1], fill=255)
        elif corner_name == "BR":
            if bw_h > 0: d.rectangle([0, S - bw_h, S - 1, S - 1], fill=255)
            if bw_v > 0: d.rectangle([S - bw_v, 0, S - 1, S - 1], fill=255)
        else:  # BL
            if bw_h > 0: d.rectangle([0, S - bw_h, S - 1, S - 1], fill=255)
            if bw_v > 0: d.rectangle([0, 0, bw_v - 1, S - 1], fill=255)

        return mask

    
    def _apply_precise_rotation(self, img: Image.Image, angle: int) -> Image.Image:
        """使用transpose进行精确旋转，避免插值"""
        angle = angle % 360
        if angle == 0:
            return img
        elif angle == 90:
            return img.transpose(Image.Transpose.ROTATE_90)
        elif angle == 180:
            return img.transpose(Image.Transpose.ROTATE_180)
        elif angle == 270:
            return img.transpose(Image.Transpose.ROTATE_270)
        else:
            # 其他角度使用传统旋转
            return img.rotate(angle, expand=True)

    def render_corner_motifs(
        self,
        canvas: Image.Image,
        asset_path: Optional[str],
        corner_boxes: List[Tuple[int, int, int, int]],
        corner_mode: str = "asset",
        fit: str = "contain",
        padding_ratio: float = 0.06,
        rotation_strategy: str = "rotate",
        trim_alpha: bool = True,
        bg_color: Tuple[int, int, int] = (255, 255, 255)
    ) -> Image.Image:
        """
        渲染角花到画布上
        
        Args:
            canvas: 目标画布
            asset_path: 角花素材路径
            corner_boxes: 四个角框的坐标 [TL, TR, BR, BL]
            corner_mode: 角模式 ("blank", "asset", "join")
            fit: 填充方式 ("contain", "cover")
            padding_ratio: 安全边距比例
            rotation_strategy: 旋转策略 ("rotate", "mirror")
            trim_alpha: 是否裁剪透明边
            bg_color: 背景颜色
            
        Returns:
            渲染了角花的新画布
        """
        # 如果模式是blank或没有素材路径，返回原画布
        if corner_mode == "blank" or not asset_path or not os.path.exists(asset_path):
            self.logger.debug(f"跳过角花渲染: mode={corner_mode}, asset_path={asset_path}")
            return canvas
            
        if corner_mode == "join":
            self.logger.warning("join模式暂未实现，使用blank模式")
            return canvas
            
        try:
            # 加载并预处理素材
            asset_img = self._load_and_trim_asset(asset_path, trim_alpha)
            if not asset_img:
                self.logger.warning(f"无法加载角花素材: {asset_path}")
                return canvas
                
            self.logger.info(f"开始渲染角花: {os.path.basename(asset_path)}")
            self.logger.debug(f"素材尺寸: {asset_img.size}, 角框数量: {len(corner_boxes)}")
            
            # 创建角花图层
            corner_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
            
            # 渲染四个角
            corner_names = ["TL", "TR", "BR", "BL"]
            for i, (corner_name, corner_box) in enumerate(zip(corner_names, corner_boxes)):
                if corner_box and len(corner_box) == 4 and corner_box[2] > corner_box[0] and corner_box[3] > corner_box[1]:
                    corner_layer = self._render_single_corner(
                        corner_layer, asset_img, corner_box, i, corner_name,
                        fit, padding_ratio, rotation_strategy
                    )
                    
            # 合成到原画布
            if corner_layer.getbbox():  # 如果角花图层有内容
                canvas.paste(corner_layer, (0, 0), corner_layer)
                self.logger.info("角花渲染完成")
            else:
                self.logger.warning("角花图层为空，跳过合成")
                
        except Exception as e:
            self.logger.error(f"角花渲染失败: {e}")
            
        return canvas
        
    def _load_and_trim_asset(self, asset_path: str, trim_alpha: bool) -> Optional[Image.Image]:
        """加载并裁剪角花素材"""
        try:
            img = Image.open(asset_path).convert("RGBA")
            self.logger.debug(f"加载角花素材: {os.path.basename(asset_path)}, 原始尺寸: {img.size}")
            
            if trim_alpha:
                # 裁剪透明边框
                bbox = img.getbbox()
                if bbox:
                    img = img.crop(bbox)
                    self.logger.debug(f"裁剪透明边后尺寸: {img.size}")
                else:
                    self.logger.warning("素材完全透明，无法裁剪")
                    return None
                    
            return img
            
        except Exception as e:
            self.logger.error(f"加载角花素材失败: {e}")
            return None
            
    def _render_single_corner(
        self,
        layer: Image.Image,
        asset: Image.Image,
        corner_box: Tuple[int, int, int, int],
        corner_index: int,
        corner_name: str,
        fit: str,
        padding_ratio: float,
        rotation_strategy: str
    ) -> Image.Image:
        """渲染单个角花"""
        try:
            x1, y1, x2, y2 = corner_box
            box_width = x2 - x1
            box_height = y2 - y1
            
            self.logger.debug(f"渲染{corner_name}角花: 框区域({x1},{y1},{x2},{y2}), 尺寸{box_width}x{box_height}")
            
            # 计算有效区域（减去padding）
            padding_x = int(box_width * padding_ratio)
            padding_y = int(box_height * padding_ratio)
            
            effective_width = max(1, box_width - 2 * padding_x)
            effective_height = max(1, box_height - 2 * padding_y)
            
            self.logger.debug(f"有效区域尺寸: {effective_width}x{effective_height}, padding: {padding_x}x{padding_y}")
            
            # 缩放素材适应有效区域
            scaled_asset = self._scale_asset_to_fit(asset, effective_width, effective_height, fit)
            if not scaled_asset:
                return layer
                
            # 应用旋转或镜像
            transformed_asset = self._apply_transformation(scaled_asset, corner_index, rotation_strategy)
            
            # 计算居中位置
            center_x = x1 + box_width // 2
            center_y = y1 + box_height // 2
            paste_x = center_x - transformed_asset.width // 2
            paste_y = center_y - transformed_asset.height // 2
            
            self.logger.debug(f"粘贴位置: ({paste_x},{paste_y}), 变换后尺寸: {transformed_asset.size}")
            
            # 粘贴到图层
            layer.paste(transformed_asset, (paste_x, paste_y), transformed_asset)
            
        except Exception as e:
            self.logger.error(f"渲染{corner_name}角花失败: {e}")
            
        return layer
        
    def _scale_asset_to_fit(
        self,
        asset: Image.Image,
        target_width: int,
        target_height: int,
        fit: str
    ) -> Optional[Image.Image]:
        """缩放素材以适应目标区域"""
        try:
            asset_width, asset_height = asset.size
            
            if fit == "contain":
                # 完整显示，按最小比例缩放
                scale_x = target_width / asset_width
                scale_y = target_height / asset_height
                scale = min(scale_x, scale_y)
            else:  # cover
                # 填满区域，按最大比例缩放（可能裁切）
                scale_x = target_width / asset_width
                scale_y = target_height / asset_height
                scale = max(scale_x, scale_y)
                
            # 限制缩放范围
            scale = max(0.01, min(10.0, scale))
            
            new_width = max(1, int(asset_width * scale))
            new_height = max(1, int(asset_height * scale))
            
            self.logger.debug(f"缩放素材: {asset.size} -> {new_width}x{new_height}, scale={scale:.3f}, fit={fit}")
            
            return asset.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
        except Exception as e:
            self.logger.error(f"缩放素材失败: {e}")
            return None
            
    def _apply_transformation(
        self,
        asset: Image.Image,
        corner_index: int,
        strategy: str
    ) -> Image.Image:
        """应用旋转或镜像变换"""
        try:
            if strategy == "rotate":
                # 0/90/180/270度旋转
                angles = [0, -90, 180, 90]  # TL, TR, BR, BL
                angle = angles[corner_index]
                
                if angle != 0:
                    asset = asset.rotate(angle, expand=True)
                    self.logger.debug(f"旋转角花: {angle}度")
                    
            elif strategy == "mirror":
                # 镜像策略
                if corner_index == 1:  # TR - 水平镜像
                    asset = asset.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    self.logger.debug("TR角花应用水平镜像")
                elif corner_index == 2:  # BR - 水平+垂直镜像
                    asset = asset.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    asset = asset.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                    self.logger.debug("BR角花应用水平+垂直镜像")
                elif corner_index == 3:  # BL - 垂直镜像
                    asset = asset.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                    self.logger.debug("BL角花应用垂直镜像")
                # TL保持原样
                
            return asset
            
        except Exception as e:
            self.logger.error(f"变换角花失败: {e}")
            return asset
            
    def calculate_corner_boxes(
        self,
        canvas_size_px: int,
        bleed_px: int,
        outer_border_width_px: int,
        inner_border_width_px: int,
        outer_corner_eff_px: int,
        inner_corner_eff_px: int,
        border_type: str = "outer"
    ) -> List[Tuple[int, int, int, int]]:
        """
        计算角框坐标
        
        Args:
            canvas_size_px: 画布尺寸（像素）
            bleed_px: 出血区域（像素）
            outer_border_width_px: 外边框宽度（像素）
            inner_border_width_px: 内边框宽度（像素）
            outer_corner_eff_px: 外角有效尺寸（像素）
            inner_corner_eff_px: 内角有效尺寸（像素）
            border_type: 边框类型 ("outer" 或 "inner")
            
        Returns:
            四个角框的坐标列表 [TL, TR, BR, BL]
        """
        try:
            if border_type == "outer":
                # 外角框：从出血线内开始
                margin = bleed_px
                corner_size = outer_corner_eff_px
            else:  # inner
                # 内角框：从内边框外边缘开始
                margin = bleed_px + outer_border_width_px
                corner_size = inner_corner_eff_px
                
            # 计算四个角框
            boxes = [
                # TL (左上)
                (margin, margin, margin + corner_size, margin + corner_size),
                # TR (右上)
                (canvas_size_px - margin - corner_size, margin,
                 canvas_size_px - margin, margin + corner_size),
                # BR (右下)
                (canvas_size_px - margin - corner_size, canvas_size_px - margin - corner_size,
                 canvas_size_px - margin, canvas_size_px - margin),
                # BL (左下)
                (margin, canvas_size_px - margin - corner_size,
                 margin + corner_size, canvas_size_px - margin)
            ]
            
            self.logger.debug(f"计算{border_type}角框: margin={margin}, corner_size={corner_size}")
            for i, box in enumerate(boxes):
                corner_names = ["TL", "TR", "BR", "BL"]
                self.logger.debug(f"  {corner_names[i]}: {box}")
                
            return boxes
            
        except Exception as e:
            self.logger.error(f"计算角框坐标失败: {e}")
            return [None, None, None, None]
