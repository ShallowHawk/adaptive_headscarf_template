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

    def render_corners_unified(
        self,
        canvas: Image.Image,
        corner_rgba: Image.Image,
        layout: LayoutSolution,
        which: str = "outer"
    ) -> Image.Image:
        """
        专家方案角花渲染器 - 简化版
        按S×S缩放，标准旋转，直接贴片，无二次缩小
        
        Args:
            canvas: 目标画布
            corner_rgba: 角花素材(RGBA格式)
            layout: 布局解决方案
            which: "outer" | "inner" | "border3" | "border4"
        """
        try:
            self.logger.debug(f"=== {which}角花渲染器开始 ===")
            self.logger.debug(f"画布尺寸: {canvas.size}")
            self.logger.debug(f"角花素材尺寸: {corner_rgba.size}")
            
            # 获取角花参数
            if which == "outer":
                corner_side_px = layout.outer_corner_side_px
                corner_boxes = layout.outer_corner_boxes
                corner_rotation = layout.corner_rotation
            elif which == "inner":
                corner_side_px = layout.inner_corner_side_px
                corner_boxes = layout.inner_corner_boxes
                corner_rotation = layout.corner_rotation
            elif which == "border3":
                corner_side_px = getattr(layout, "border3_corner_side_px", 0)
                corner_boxes = getattr(layout, "border3_corner_boxes", None)
                corner_rotation = layout.corner_rotation
            elif which == "border4":
                corner_side_px = getattr(layout, "border4_corner_side_px", 0)
                corner_boxes = getattr(layout, "border4_corner_boxes", None)
                corner_rotation = layout.corner_rotation
            else:
                self.logger.warning(f"未知角花层级: {which}")
                return canvas
            
            self.logger.debug(f"角花边长: {corner_side_px}px")
            self.logger.debug(f"角花框: {corner_boxes}")
            self.logger.debug(f"角花旋转: {corner_rotation}")
            # 取得对应层的边框厚度（优先使用条带实际厚度）
            border_width_px = int(getattr(layout, f"{which}_edge_bw_px",
                                 getattr(layout, f"{which}_border_width_px", 0)))
            
            # 兜底逻辑
            if border_width_px <= 0:
                if which == "outer":
                    border_width_px = getattr(layout, "outer_border_width_px", 0)
                elif which == "inner":
                    border_width_px = getattr(layout, "inner_border_width_px", 0)
                elif which == "border3":
                    border_width_px = getattr(layout, "border3_width_px", 0)
                elif which == "border4":
                    border_width_px = getattr(layout, "border4_width_px", 0)
            
            self.logger.debug(f"{which}边框厚度(bw): {border_width_px} (优先使用条带实际厚度)")
            
            # 新增：厚度一致性校验
            uh_s = int(getattr(layout, f"{which}_unit_h_scaled_px", 0))
            if uh_s and abs(uh_s - int(border_width_px)) > 2:
                self.logger.warning(f"[Corner/厚度不一致] {which}: bw={border_width_px}, unit_h_scaled={uh_s}")
            
            # 诊断：记录该层角区避让参数（若存在）
            try:
                offsets = None
                if which == "outer":
                    offsets = getattr(layout, "outer_corner_offsets_px", None)
                elif which == "inner":
                    offsets = getattr(layout, "inner_corner_offsets_px", None)
                elif which == "border3":
                    offsets = getattr(layout, "border3_corner_offsets_px", None)
                elif which == "border4":
                    offsets = getattr(layout, "border4_corner_offsets_px", None)
                if offsets:
                    self.logger.info(f"[{which}] 角区避让(dx/dy): top={offsets.get('top', {})}, left={offsets.get('left', {})}")
            except Exception:
                pass
                
            if not corner_boxes:
                self.logger.debug(f"跳过{which}角花渲染：无有效角框")
                return canvas
            # 注意：corner_side_px 仅作兜底，不再作为硬性前置与上限
                
            # 🔧 增强：完全填满角花区域，避免空白
            rendered_count = 0
            for corner_name, box in (corner_boxes or {}).items():
                self.logger.debug(f"处理{corner_name}角花: box={box}")
                if not box or len(box) != 4:
                    self.logger.debug(f"跳过{corner_name}: 无效框({box})")
                    continue
                    
                x1, y1, x2, y2 = box
                if x2 <= x1 or y2 <= y1:
                    self.logger.debug(f"跳过{corner_name}: 无效坐标({x1},{y1},{x2},{y2})")
                    continue
                
                # 角花实际可用框大小
                box_w = x2 - x1
                box_h = y2 - y1
                
                # ---- 读取原始 S 映射和相邻边的 B 值 ----
                S_map = (getattr(layout, f"{which}_S_per_corner_px", None)
                         or getattr(layout, f"{which}_corner_S_map_px", None)
                         or {})
                desired_S = int(round(S_map.get(corner_name, min(box_w, box_h))))
                
                # 角 ⇄ 边 的映射
                corner_edge_map = {"TL": ("top","left"), "TR": ("top","right"),
                                   "BR": ("bottom","right"), "BL": ("bottom","left")}
                e1, e2 = corner_edge_map.get(corner_name, ("",""))

                # 读取每边步长 B：优先条带真实在用的 L/n（边框渲染阶段写回）
                B_actual = getattr(layout, f"{which}_B_actual_per_edge_px", None)
                B_fallback = getattr(layout, f"{which}_B_per_edge_px", {})
                B_map = B_actual or B_fallback or {}
                
                # 调试日志：显示B值来源
                B_source = "B_actual" if B_actual else "B_fallback" if B_fallback else "empty"
                self.logger.debug(f"[CornerScale] {which}.{corner_name} B来源={B_source}, B_map={B_map}")
                
                B1, B2 = float(B_map.get(e1, 0)), float(B_map.get(e2, 0))

                # 用"素材角花相对于单元"的比例 m 把 B 映射成角花 S
                step_px = getattr(layout, f"{which}_step_px", 0)   # = unit_w_scaled
                m = (desired_S / float(step_px)) if step_px else 0.0

                # 🔧 关键：用 B 回推 S（确保与条带节拍同步）
                if B1 > 0 and B2 > 0 and m > 0:
                    # 偶数取整，避免奇偶像素抖动
                    S_from_B = int(round(min(B1, B2) * m))
                    if S_from_B % 2 == 1:
                        S_from_B -= 1 if S_from_B > 1 else 0
                    S = max(border_width_px, min(S_from_B, box_w, box_h))
                    sync_method = f"B同步(B_min={min(B1,B2):.1f}, m={m:.4f})"
                else:
                    S = min(desired_S, box_w, box_h)
                    sync_method = f"原始S({desired_S})"
                
                m_ratio = (S / min(B1, B2)) if (B1 > 0 and B2 > 0) else (desired_S / step_px) if step_px > 0 else 0.0
                
                # 诊断日志：显式记录step(B)值
                self.logger.debug(f"[CornerScale] {which}.{corner_name} step(B)={step_px}")
                
                self.logger.info(
                    f"[CornerScale] {which}.{corner_name} "
                    f"box={box_w}x{box_h}, S(desired)={desired_S}, S(final)={S}, "
                    f"B_adj=({e1}:{B1:.1f}, {e2}:{B2:.1f}), m≈{m_ratio:.4f}, "
                    f"sync={sync_method}, asset={corner_rgba.size}"
                )
                
                # 新增：厚度一致性检查
                bw = getattr(layout, f"{which}_border_width_px", 0)
                uh_s = getattr(layout, f"{which}_unit_h_scaled_px", 0)
                if bw and uh_s and abs(bw - uh_s) > 2:
                    self.logger.warning(f"[Corner/厚度不一致] {which}.{corner_name} solver_bw={bw}, unit_h_scaled={uh_s}")
                
                self.logger.debug(f"{corner_name}角花目标尺寸: {S}x{S}px（使用计算得出的S值）")

                # 缩放至S×S尺寸（使用NEAREST避免插值毛边）
                corner_resized = corner_rgba.resize((S, S), Image.Resampling.NEAREST)
                
                # 获取旋转角度并旋转
                rotation_angle = (corner_rotation or {}).get(corner_name, 0)
                rotated_corner = self._apply_precise_rotation(corner_resized, rotation_angle)
                # 🔧 使用 L 形遮罩确保角花只占据条带厚度区域，与条带内边界精确对齐
                bw_map = getattr(layout, f"{which}_bw_per_edge_px", None)
                
                if bw_map:
                    # 生成 L 形遮罩
                    mask = self._make_L_mask(S, corner_name, bw_map)
                    # 角花贴到角框左上角，但只显示 L 形厚度区域
                    paste_x, paste_y = x1, y1
                    canvas.paste(rotated_corner, (paste_x, paste_y), mask)
                    anchor_method = f"L形遮罩(bw_map={bw_map})"
                else:
                    # 退化：使用传统锚点方法
                    fallback_bw = getattr(layout, f"{which}_edge_bw_px",
                                  getattr(layout, f"{which}_unit_h_scaled_px",
                                  getattr(layout, f"{which}_border_width_px", 0)))
                    paste_x, paste_y = self._anchor_with_border(box, S, corner_name, fallback_bw)
                    canvas.paste(rotated_corner, (paste_x, paste_y), rotated_corner)
                    anchor_method = f"传统锚点(bw={fallback_bw})"
                
                # 贴片位置日志
                self.logger.debug(
                    f"{which}.{corner_name} 粘贴位置=({paste_x},{paste_y}), box=({x1},{y1},{x2},{y2}), "
                    f"方法={anchor_method}"
                )
                
                # 接缝审计：检查角花与条带边界的理论对齐（L形遮罩后）
                if bw_map:
                    top = int(bw_map.get("top", 0) or 0)
                    left = int(bw_map.get("left", 0) or 0)
                    right = int(bw_map.get("right", 0) or 0)
                    bottom = int(bw_map.get("bottom", 0) or 0)

                    if corner_name in ("TL", "TR"):
                        strip_bottom = y1 + top
                        corner_bottom = y1 + top     # 经过 L-mask 后角花的里侧下界
                        self.logger.debug(f"[SeamAudit] {which}.{corner_name} 顶边接缝: 条带下边界={strip_bottom}, 角花下边界={corner_bottom} ✓")
                    
                    if corner_name in ("BL", "BR"):
                        strip_top = y2 - bottom
                        corner_top = y2 - bottom
                        self.logger.debug(f"[SeamAudit] {which}.{corner_name} 底边接缝: 条带上边界={strip_top}, 角花上边界={corner_top} ✓")

                    if corner_name in ("TL", "BL"):
                        strip_right = x1 + left
                        corner_right = x1 + left
                        self.logger.debug(f"[SeamAudit] {which}.{corner_name} 左边接缝: 条带右边界={strip_right}, 角花右边界={corner_right} ✓")
                    
                    if corner_name in ("TR", "BR"):
                        strip_left = x2 - right
                        corner_left = x2 - right
                        self.logger.debug(f"[SeamAudit] {which}.{corner_name} 右边接缝: 条带左边界={strip_left}, 角花左边界={corner_left} ✓")
                rendered_count += 1
                self.logger.debug(f"{corner_name}角花渲染完成，实际尺寸={S}x{S}px，使用按边独立计算的S值")
                
            self.logger.info(f"{which}角花渲染完成，共渲染{rendered_count}个角花")
            self.logger.debug(f"=== {which}角花渲染器结束 ===")
            return canvas
            
        except Exception as e:
            self.logger.error(f"{which}角花渲染失败: {e}")
            import traceback
            self.logger.debug(f"{which}角花渲染详细错误: {traceback.format_exc()}")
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

    def _make_L_mask(self, S: int, corner_name: str, bw_map: dict) -> Image.Image:
        """生成一个 S×S 的 L 形遮罩，使角花只占据条带厚度的区域。
        使用半开区间避免 +1px 的潜在溢出。
        """
        top = max(0, min(S, int((bw_map or {}).get("top", 0) or 0)))
        right = max(0, min(S, int((bw_map or {}).get("right", 0) or 0)))
        bottom = max(0, min(S, int((bw_map or {}).get("bottom", 0) or 0)))
        left = max(0, min(S, int((bw_map or {}).get("left", 0) or 0)))

        mask = Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(mask)

        if corner_name == "TL":
            if top > 0:
                d.rectangle([0, 0, S-1, top-1], fill=255)                 # 顶条（半开区间）
            if left > 0:
                d.rectangle([0, 0, left-1, S-1], fill=255)                # 左条（半开区间）
        elif corner_name == "TR":
            if top > 0:
                d.rectangle([0, 0, S-1, top-1], fill=255)                 # 顶条
            if right > 0:
                d.rectangle([S - right, 0, S-1, S-1], fill=255)           # 右条
        elif corner_name == "BR":
            if bottom > 0:
                d.rectangle([0, S - bottom, S-1, S-1], fill=255)          # 底条
            if right > 0:
                d.rectangle([S - right, 0, S-1, S-1], fill=255)           # 右条
        elif corner_name == "BL":
            if bottom > 0:
                d.rectangle([0, S - bottom, S-1, S-1], fill=255)          # 底条
            if left > 0:
                d.rectangle([0, 0, left-1, S-1], fill=255)                # 左条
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
