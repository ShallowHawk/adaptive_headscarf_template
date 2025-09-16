"""
BorderRenderer - 智能边框渲染器（直排 & 无裁切）
"""

from PIL import Image, ImageDraw
from typing import Tuple, Optional
import math
try:
    from .adaptive_layout_solver import LayoutSolution
    from .pattern_analyzer import UnitBox
except ImportError:
    from adaptive_layout_solver import LayoutSolution
    from pattern_analyzer import UnitBox

try:
    from .logger_manager import get_module_logger
except ImportError:
    from logger_manager import get_module_logger

class BorderRenderer:
    """智能边框渲染器（直排 & 无裁切）"""

    @staticmethod
    def normalize_color_format(color, default_color=(255, 255, 255)):
        """规范化颜色格式，确保返回3元组RGB格式
        
        Args:
            color: 输入颜色，可以是3元组、4元组或其他格式
            default_color: 默认颜色（当输入无效时使用）
            
        Returns:
            Tuple[int, int, int]: 标准化的RGB 3元组
        """
        try:
            if isinstance(color, (tuple, list)) and len(color) >= 3:
                # 取前3个值作为RGB
                rgb = tuple(int(c) for c in color[:3])
                # 确保RGB值在有效范围内
                rgb = tuple(max(0, min(255, c)) for c in rgb)
                return rgb
            else:
                return default_color
        except (ValueError, TypeError):
            return default_color

    def __init__(self):
        self.dpi = 300
        self.logger = get_module_logger('border')
    
    def cm_to_px(self, cm: float) -> int:
        """将厘米转换为像素"""
        return int(round(cm * self.dpi / 2.54))

    def render_edges_with_avoidance(
        self,
        canvas: Image.Image,
        unit_rgba: Image.Image,
        layout: LayoutSolution,
        which: str = "outer",   # "outer" | "inner" | "border3" | "border4"
        overlap_px: int = 0
    ) -> Image.Image:
        """
        专家方案边框渲染器 - 精确避让逻辑
        按照专家方案：四边按dx/dy避让，步长step，不裁半格
        
        Args:
            canvas: 目标画布
            unit_rgba: 边框单位素材(RGBA格式)
            layout: 布局解决方案
            which: "outer" | "inner" | "border3" | "border4"
        """
        try:
            # 根据边框层级选择对应参数
            if which == "outer":
                step = layout.outer_step_px
                offsets = layout.outer_corner_offsets_px
                declared = getattr(layout, 'outer_border_width_px', step)
            elif which == "inner":
                step = layout.inner_step_px
                offsets = layout.inner_corner_offsets_px
                declared = getattr(layout, 'inner_border_width_px', step)
            elif which == "border3":
                step = getattr(layout, "border3_step_px", 0)
                offsets = getattr(layout, "border3_corner_offsets_px", None)
                declared = getattr(layout, "border3_width_px", step or 0)
            elif which == "border4":
                step = getattr(layout, "border4_step_px", 0)
                offsets = getattr(layout, "border4_corner_offsets_px", None)
                declared = getattr(layout, "border4_width_px", step or 0)
            else:
                self.logger.warning(f"未知的边框层级: {which}")
                return canvas
            
            # 🔧 方案A：不再强制覆盖layout厚度，保持求解器计算的值
            step = unit_rgba.width
            
            # 获取求解器计算的厚度（不再使用素材高度）
            if which == "outer":
                border_width = getattr(layout, "outer_border_width_px", unit_rgba.height)
            elif which == "inner":
                border_width = getattr(layout, "inner_border_width_px", unit_rgba.height)
            elif which == "border3":
                border_width = getattr(layout, "border3_width_px", unit_rgba.height)
            elif which == "border4":
                border_width = getattr(layout, "border4_width_px", unit_rgba.height)
            else:
                border_width = unit_rgba.height  # 兜底
            
            # 保持layout中求解器计算的厚度值，不再强制同步素材高度
            self.logger.info(f"[厚度策略] {which} 使用求解器厚度={border_width}，素材高度={unit_rgba.height}")
            
            self.logger.info(f"[渲染] {which}边框渲染开始")
            self.logger.info(f"[渲染] 素材尺寸: unit_rgba={unit_rgba.width}x{unit_rgba.height}")
            self.logger.info(f"[渲染] 使用参数: step={step}, 厚度策略=按求解器计算")
                
            if step <= 0 or not offsets:
                self.logger.debug(f"跳过{which}边框渲染：参数无效")
                return canvas
                
            # 基础坐标（按层级内缩）
            L0 = layout.bleed_px
            T0 = L0
            R0 = layout.canvas_px - L0
            B0 = layout.canvas_px - L0

            inset = 0
            if which in ("inner", "border3", "border4"):
                inset += getattr(layout, "outer_border_width_px", 0)
            if which in ("border3", "border4"):
                inset += getattr(layout, "inner_border_width_px", 0)
            if which == "border4":
                inset += getattr(layout, "border3_width_px", 0)

            L = L0 + inset
            T = T0 + inset
            R = R0 - inset
            B = B0 - inset
            
            self.logger.info(f"[渲染] {which}基准坐标: L={L}, T={T}, R={R}, B={B} (margin={L0}+{inset})")
            
            # 读取避让距离
            dx_left = offsets["top"]["left"]
            dx_right = offsets["top"]["right"]  
            dy_top = offsets["left"]["top"]
            dy_bottom = offsets["left"]["bottom"]
            
            self.logger.info(f"[渲染] 避让距离: dx_left={dx_left}, dx_right={dx_right}, dy_top={dy_top}, dy_bottom={dy_bottom}")
            
            # 🔧 改动点C：添加SeamCheck日志，验证边条region使用了正确的角花避让
            self.logger.info(f"[SeamCheck] {which}.top start=L({L})+S_L({dx_left}) → {L+dx_left} ; end=R({R})-S_R({dx_right}) → {R-dx_right}")
            self.logger.info(f"[SeamCheck] {which}.left start=T({T})+S_T({dy_top}) → {T+dy_top} ; end=B({B})-S_B({dy_bottom}) → {B-dy_bottom}")
            
            # 诊断：交叉校验边框起止与角框边界是否一致
            try:
                if which == "outer":
                    boxes = getattr(layout, "outer_corner_boxes", None)
                elif which == "inner":
                    boxes = getattr(layout, "inner_corner_boxes", None)
                elif which == "border3":
                    boxes = getattr(layout, "border3_corner_boxes", None)
                else:  # border4
                    boxes = getattr(layout, "border4_corner_boxes", None)
                if boxes:
                    tl = boxes.get("TL")
                    tr = boxes.get("TR")
                    bl = boxes.get("BL")
                    br = boxes.get("BR")
                    if all(v and len(v) == 4 for v in [tl, tr, bl, br]):
                        top_start_expected = tl[2]
                        top_end_expected = tr[0]
                        left_start_expected = tl[3]
                        left_end_expected = bl[1]
                        self.logger.info(
                            f"[{which}] 对齐检查: top_start≈TL.x2({top_start_expected}), top_end≈TR.x1({top_end_expected}), "
                            f"left_start≈TL.y2({left_start_expected}), left_end≈BL.y1({left_end_expected})"
                        )
            except Exception:
                pass
            
            # 🔧 误差扩散方案：使用预计算的边缘度量
            if which == "outer":
                edge_metrics = layout.outer_edge_metrics
            elif which == "inner":
                edge_metrics = layout.inner_edge_metrics
            elif which == "border3":
                edge_metrics = getattr(layout, "border3_edge_metrics", None)
            else:  # border4
                edge_metrics = getattr(layout, "border4_edge_metrics", None)
                
            if not edge_metrics:
                self.logger.warning(f"{which}边框缺少边缘度量数据，跳过渲染")
                return canvas
            
            # 🔧 角框对齐优化：如果有角框数据，强制起止以角框为准
            corner_boxes = None
            if which == "outer":
                corner_boxes = getattr(layout, "outer_corner_boxes", None)
            elif which == "inner":
                corner_boxes = getattr(layout, "inner_corner_boxes", None)
            elif which == "border3":
                corner_boxes = getattr(layout, "border3_corner_boxes", None)
            elif which == "border4":
                corner_boxes = getattr(layout, "border4_corner_boxes", None)

            # 误差扩散式边框铺设
            # 顶边
            if edge_metrics["top"]["count"] > 0:
                if corner_boxes and "TL" in corner_boxes and "TR" in corner_boxes:
                    # 使用角框坐标确保精确对齐
                    start = corner_boxes["TL"][2] - max(0, overlap_px)  # TL右边界
                    end = corner_boxes["TR"][0] + max(0, overlap_px)    # TR左边界
                    self.logger.debug(f"[对齐] 顶边使用角框对齐: TL.x2={corner_boxes['TL'][2]}, TR.x1={corner_boxes['TR'][0]}")
                else:
                    start = L + dx_left - max(0, overlap_px)
                    end = R - dx_right + max(0, overlap_px)
                self.logger.info(f"[渲染] 顶边: start={start}(L{L}+dx{dx_left}), end={end}(R{R}-dx{dx_right}), 长度={end-start}")
                positions = self._justified_positions(start, end, step)
                self.logger.info(f"[渲染] 顶边砖块位置: {positions[:3]}{'...' if len(positions) > 3 else ''} (共{len(positions)}块)")
                rotated_unit = self._apply_precise_rotation(unit_rgba, layout.edge_rotation["top"])
                for x in positions:
                    canvas.paste(rotated_unit, (x, T), rotated_unit)
            
            # 底边
            if edge_metrics["bottom"]["count"] > 0:
                if corner_boxes and "BL" in corner_boxes and "BR" in corner_boxes:
                    # 使用角框坐标确保精确对齐
                    start = corner_boxes["BL"][2] - max(0, overlap_px)  # BL右边界
                    end = corner_boxes["BR"][0] + max(0, overlap_px)    # BR左边界
                    self.logger.debug(f"[对齐] 底边使用角框对齐: BL.x2={corner_boxes['BL'][2]}, BR.x1={corner_boxes['BR'][0]}")
                else:
                    start = L + dx_left - max(0, overlap_px)
                    end = R - dx_right + max(0, overlap_px)
                positions = self._justified_positions(start, end, step)
                rotated_unit = self._apply_precise_rotation(unit_rgba, layout.edge_rotation["bottom"])
                # 🔧 使用砖块实际厚度而非border_width
                actual_thickness = rotated_unit.height
                for x in positions:
                    canvas.paste(rotated_unit, (x, B - actual_thickness), rotated_unit)
            
            # 左边
            if edge_metrics["left"]["count"] > 0:
                if corner_boxes and "TL" in corner_boxes and "BL" in corner_boxes:
                    # 使用角框坐标确保精确对齐
                    start = corner_boxes["TL"][3] - max(0, overlap_px)  # TL下边界
                    end = corner_boxes["BL"][1] + max(0, overlap_px)    # BL上边界
                    self.logger.debug(f"[对齐] 左边使用角框对齐: TL.y2={corner_boxes['TL'][3]}, BL.y1={corner_boxes['BL'][1]}")
                else:
                    start = T + dy_top - max(0, overlap_px)
                    end = B - dy_bottom + max(0, overlap_px)
                self.logger.info(f"[渲染] 左边: start={start}(T{T}+dy{dy_top}), end={end}(B{B}-dy{dy_bottom}), 长度={end-start}")
                positions = self._justified_positions(start, end, step)
                self.logger.info(f"[渲染] 左边砖块位置: {positions[:3]}{'...' if len(positions) > 3 else ''} (共{len(positions)}块)")
                rotated_unit = self._apply_precise_rotation(unit_rgba, layout.edge_rotation["left"])
                for y in positions:
                    canvas.paste(rotated_unit, (L, y), rotated_unit)
            
            # 右边
            if edge_metrics["right"]["count"] > 0:
                if corner_boxes and "TR" in corner_boxes and "BR" in corner_boxes:
                    # 使用角框坐标确保精确对齐
                    start = corner_boxes["TR"][3] - max(0, overlap_px)  # TR下边界
                    end = corner_boxes["BR"][1] + max(0, overlap_px)    # BR上边界
                    self.logger.debug(f"[对齐] 右边使用角框对齐: TR.y2={corner_boxes['TR'][3]}, BR.y1={corner_boxes['BR'][1]}")
                else:
                    start = T + dy_top - max(0, overlap_px)
                    end = B - dy_bottom + max(0, overlap_px)
                positions = self._justified_positions(start, end, step)
                rotated_unit = self._apply_precise_rotation(unit_rgba, layout.edge_rotation["right"])
                # 🔧 使用砖块实际厚度而非border_width（旋转270°后厚度体现在width）
                actual_thickness = rotated_unit.width
                for y in positions:
                    canvas.paste(rotated_unit, (R - actual_thickness, y), rotated_unit)
                
            self.logger.info(f"{which}边框避让渲染完成: dx=({dx_left},{dx_right}), dy=({dy_top},{dy_bottom}), step={step}")
            return canvas
            
        except Exception as e:
            self.logger.error(f"{which}边框避让渲染失败: {e}")
            return canvas
    
    def _justified_positions(self, start, end, step):
        """
        离散线性回退法（严格端对齐版）
        在 [start, end] 用不变的砖宽 step 铺满，使最后一块右缘/下缘 **严格等于 end**。
        """
        import math
        length = max(0, end - start)
        if length <= 0:
            return []
        n = max(1, math.ceil(length / step))
        if n == 1:
            return [start]

        overlap_total = n * step - length     # 需要"吃掉"的总像素
        pos = []
        # 关键：第 i 块左缘 = start + i*step - floor(i*overlap_total/(n-1))
        # 这样自然得到 pos[-1] + step == end
        for i in range(n):
            backoff = (i * overlap_total) // (n - 1)
            x = start + i * step - backoff
            pos.append(x)
        return pos

    def _justified_positions_fixed_n(self, start, end, step, n):
        """
        固定块数的位置生成（严格端对齐版）
        根据固定 n 生成位置，保证最后一块右缘/下缘严格对齐到 end
        """
        length = max(0, end - start)
        if n <= 0 or length <= 0 or step <= 0:
            return []
        # 总偏差（>0 代表需要"吃掉"这么多像素）
        overlap_total = n * step - length
        pos = []
        for i in range(n):
            # 线性误差扩散：平均摊到每个间隙，保证最后一块右缘==end
            backoff = (i * overlap_total) // max(1, (n - 1)) if n > 1 else 0
            x = start + i * step - backoff
            pos.append(x)
        return pos
    
    # 旧的边框渲染方法已被误差扩散方案替代，此处移除
    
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

    # === 新增：切向缩放，保持厚度 ===
    def create_scaled_unit_tangential(
        self,
        pattern_img: Image.Image,
        unit_box: UnitBox,
        scale_x: float
    ) -> Image.Image:
        """
        仅沿条带方向缩放（宽度*scale_x），高度不变，从而保持边框厚度。
        """
        scale_x = max(0.01, min(10.0, float(scale_x)))
        x1 = unit_box.x_offset
        y1 = 0
        x2 = min(x1 + unit_box.width, pattern_img.width)
        y2 = min(unit_box.height, pattern_img.height)
        unit = pattern_img.crop((x1, y1, x2, y2))
        new_w = max(1, int(round(unit_box.width * scale_x)))
        new_h = max(1, int(unit_box.height))  # 厚度保持不变
        return unit.resize((new_w, new_h), Image.Resampling.LANCZOS)

    def _compose_region_horizontal(self, unit: Image.Image, span_w: int, border_h: int,
                                   n: int, keep_thickness: bool, lock_first: bool = False, step_px: float = None) -> Image.Image:
        """在宽为 span_w、高为 border_h 的透明region里，横向铺 n 块，保证总宽恰好 == span_w。
        
        Args:
            lock_first: 是否锁定第一块宽度为 round(step_px)
            step_px: 理论步长，用于锁定第一块
        """
        region = Image.new("RGBA", (max(1, int(span_w)), max(1, int(border_h))), (0, 0, 0, 0))
        if span_w <= 0 or border_h <= 0 or n <= 0:
            return region

        # 计算各块宽度
        if lock_first and step_px and n >= 2:
            # 锁定第一块宽度，其余块均分剩余像素
            w0 = int(round(step_px))
            rest = span_w - w0
            if rest > 0 and n > 1:
                base = rest // (n - 1)
                rem = rest - base * (n - 1)
                widths = [w0] + [(base + 1 if i < rem else base) for i in range(n - 1)]
            else:
                widths = [w0] + [0] * (n - 1)  # 兜底
        else:
            # 传统均分方式
            base = span_w // n
            rem = span_w - base * n
            widths = [(base + 1 if i < rem else base) for i in range(n)]

        x = 0
        for i, wi in enumerate(widths):
            if wi <= 0:
                continue
            # 🔧 统一采样路径：单次各向异性 resize，避免两次缩放的重采样差异
            tile = unit.resize((max(1, wi), max(1, border_h)), Image.Resampling.LANCZOS)
            region.paste(tile, (x, 0), tile)
            x += wi
        return region

    # === 新增：固定 n 铺排（region_canvas 方案）===
    def render_edges_fixed_count(
        self,
        canvas: Image.Image,
        unit_rgba: Image.Image,
        layout: LayoutSolution,
        which: str = "outer",
        n: int = 10,
        preserve_thickness: bool = True
    ) -> Image.Image:
        """
        Fixed‑N + region_canvas：每侧生成严格裁剪的小画布，然后整体贴回主画布。
        只依赖各侧 L（有效边长），闭式解 B=L/n，完全避免越界。
        """
        try:
            n = max(1, int(n))
            
            # === 审计：基准单元尺寸 & 预处理尺寸 ===
            if which == "outer":
                b0 = int(getattr(layout, "outer_unit_w_px", unit_rgba.width))
                h0 = int(getattr(layout, "outer_unit_h_px", unit_rgba.height))
            elif which == "inner":
                b0 = int(getattr(layout, "inner_unit_w_px", unit_rgba.width))
                h0 = int(getattr(layout, "inner_unit_h_px", unit_rgba.height))
            else:
                b0, h0 = unit_rgba.width, unit_rgba.height  # 兼容
            
            pre_w, pre_h = unit_rgba.width, unit_rgba.height
            self.logger.info(f"[Fixed‑N/审计] {which} 基准单元(b0,h0)={b0}x{h0}, 预缩放单元={pre_w}x{pre_h}, preserve_thickness={preserve_thickness}")
            
            # 新增：详细的单元尺寸审计
            layout_unit_w = getattr(layout, f"{which}_unit_w_px", 0)
            layout_unit_h = getattr(layout, f"{which}_unit_h_px", 0)
            layout_unit_w_scaled = getattr(layout, f"{which}_unit_w_scaled_px", 0)
            layout_unit_h_scaled = getattr(layout, f"{which}_unit_h_scaled_px", 0)
            self.logger.info(
                f"[Fixed‑N/审计] {which} layout单元: raw={layout_unit_w}x{layout_unit_h}, "
                f"scaled={layout_unit_w_scaled}x{layout_unit_h_scaled}"
            )
            
            # === 新增：根据 Fixed‑N 公式预计算本层各边"实际会被绘制"的厚度，并回写到 layout ===
            edges = ["top", "right", "bottom", "left"]
            B_map = getattr(layout, f"{which}_B_per_edge_px", {}) or {}
            bw_map = {}

            for e in edges:
                B_e = float(B_map.get(e, 0.0))
                if B_e <= 0:
                    continue
                # 与本函数完全一致的取整逻辑：s = B/b0, bw = round(h0*s)
                s_e = B_e / max(1, b0)
                bw_map[e] = int(round(h0 * s_e))

            if bw_map:
                bw_avg = int(round(sum(bw_map.values()) / len(bw_map)))
                old_bw = getattr(layout, f"{which}_border_width_px", None)
                setattr(layout, f"{which}_bw_per_edge_px", bw_map)     # 记录每边厚度
                setattr(layout, f"{which}_border_width_px", bw_avg)    # 覆盖统一厚度（供后续层 inset）
                self.logger.info(
                    f"[FixN/Sync] {which} 厚度回写：old={old_bw}, new(avg)={bw_avg}, per-edge={bw_map}"
                )
            
            # --- 取该层厚度与角避让参数 ---
            if which == "outer":
                offsets = layout.outer_corner_offsets_px
                bw_decl = getattr(layout, "outer_border_width_px", unit_rgba.height)
            elif which == "inner":
                offsets = layout.inner_corner_offsets_px
                bw_decl = getattr(layout, "inner_border_width_px", unit_rgba.height)
            elif which == "border3":
                offsets = getattr(layout, "border3_corner_offsets_px", None)
                bw_decl = getattr(layout, "border3_width_px", unit_rgba.height)
            elif which == "border4":
                offsets = getattr(layout, "border4_corner_offsets_px", None)
                bw_decl = getattr(layout, "border4_width_px", unit_rgba.height)
            else:
                self.logger.warning(f"未知层级: {which}")
                return canvas

            if not offsets:
                self.logger.warning(f"[Fixed-N] {which} 缺少角区避让参数，跳过")
                return canvas

            # --- 画布基准框（含本层内缩） ---
            L0 = layout.bleed_px
            T0 = L0
            R0 = layout.canvas_px - L0
            B0 = layout.canvas_px - L0

            inset = 0
            if which in ("inner", "border3", "border4"):
                inset += getattr(layout, "outer_border_width_px", 0)
            if which in ("border3", "border4"):
                inset += getattr(layout, "inner_border_width_px", 0)
            if which == "border4":
                inset += getattr(layout, "border3_width_px", 0)

            L = L0 + inset
            T = T0 + inset
            R = R0 - inset
            B = B0 - inset

            dx_left  = int(offsets["top"]["left"])
            dx_right = int(offsets["top"]["right"])
            dy_top   = int(offsets["left"]["top"])
            dy_bottom= int(offsets["left"]["bottom"])

            # --- 🔧 每条边独立求解s与bw：完全等比，不拉伸 ---
            
            def _edge_params(L, n, b0, h0):
                """每条边独立计算B、s、bw参数"""
                if n <= 0 or b0 <= 0:
                    return 0.0, 1.0, int(h0)  # 兜底
                B = float(L) / max(1, int(n))  # 步长
                s = B / float(b0)  # 缩放比例
                bw = max(1, int(round(h0 * s)))  # 厚度 = h0 * s
                return B, s, bw

            # 画布基准（含出血）
            L0 = L; T0 = T; R0 = R; B0 = B
            
            # 🔧 改动点C：每侧有效边长（考虑每条边两端不同的角花避让）
            # 获取每条边两端的避让量
            off = getattr(layout, f"{which}_corner_offsets_px", {})
            
            # 计算每条边的实际长度（使用各自两端的避让量）
            top_off = off.get("top", {})
            top_dx_left = int(top_off.get("left", dx_left))
            top_dx_right = int(top_off.get("right", dx_right))
            L_top = max(0, (R0 - L0) - top_dx_left - top_dx_right)
            
            bottom_off = off.get("bottom", {})
            bottom_dx_left = int(bottom_off.get("left", dx_left))
            bottom_dx_right = int(bottom_off.get("right", dx_right))
            L_bottom = max(0, (R0 - L0) - bottom_dx_left - bottom_dx_right)
            
            left_off = off.get("left", {})
            left_dy_top = int(left_off.get("top", dy_top))
            left_dy_bottom = int(left_off.get("bottom", dy_bottom))
            L_left = max(0, (B0 - T0) - left_dy_top - left_dy_bottom)
            
            right_off = off.get("right", {})
            right_dy_top = int(right_off.get("top", dy_top))
            right_dy_bottom = int(right_off.get("bottom", dy_bottom))
            L_right = max(0, (B0 - T0) - right_dy_top - right_dy_bottom)

            # 基准单元尺寸（原始素材尺寸，未缩放前）
            b0 = int(unit_rgba.width)   # 原始宽度
            h0 = int(unit_rgba.height)  # 原始厚度

            # 🔧 逐侧求解：每条边独立计算B、s、bw
            B_top,    s_top,    bw_top    = _edge_params(L_top,    n, b0, h0)
            B_bottom, s_bottom, bw_bottom = _edge_params(L_bottom, n, b0, h0)
            B_left,   s_left,   bw_left   = _edge_params(L_left,   n, b0, h0)
            B_right,  s_right,  bw_right  = _edge_params(L_right,  n, b0, h0)

            # ——详细日志（强烈建议保留）——
            self.logger.info(f"[Fixed‑N公式] {which}.top    L={L_top}, n={n}, B={B_top:.3f}, b0={b0}, s={s_top:.4f}, 期望厚度≈{bw_top:.1f}px")
            self.logger.info(f"[Fixed‑N公式] {which}.bottom L={L_bottom}, n={n}, B={B_bottom:.3f}, b0={b0}, s={s_bottom:.4f}, 期望厚度≈{bw_bottom:.1f}px")
            self.logger.info(f"[Fixed‑N公式] {which}.left   L={L_left}, n={n}, B={B_left:.3f}, b0={b0}, s={s_left:.4f}, 期望厚度≈{bw_left:.1f}px")
            
            # 新增：厚度一致性校验（防回归）
            layout_bw = getattr(layout, f"{which}_border_width_px", None)
            expected_bw = int(round(unit_rgba.height * (B_top / float(b0)) if b0 else unit_rgba.height))
            if layout_bw is not None and abs(expected_bw - int(layout_bw)) > 2:
                self.logger.warning(
                    f"[Fixed‑N/厚度不一致] {which}: solver_bw={layout_bw}, "
                    f"edge_expected_bw≈{expected_bw} (由 unit={unit_rgba.width}x{unit_rgba.height}, B={B_top}, b0={b0})"
                )
            self.logger.info(f"[Fixed‑N公式] {which}.right  L={L_right}, n={n}, B={B_right:.3f}, b0={b0}, s={s_right:.4f}, 期望厚度≈{bw_right:.1f}px")
            
            # --- 各侧起止坐标（基于角框精确对齐） ---
            # 获取角框数据用于对齐
            corner_boxes = getattr(layout, f"{which}_corner_boxes", None)
            
            if corner_boxes and all(corner in corner_boxes for corner in ["TL", "TR", "BR", "BL"]):
                # 使用角框坐标确保精确对齐
                top_start_x = corner_boxes["TL"][2]    # TL右边界
                top_end_x = corner_boxes["TR"][0]      # TR左边界
                
                bottom_start_x = corner_boxes["BL"][2] # BL右边界
                bottom_end_x = corner_boxes["BR"][0]   # BR左边界
                
                left_start_y = corner_boxes["TL"][3]   # TL下边界
                left_end_y = corner_boxes["BL"][1]     # BL上边界
                
                right_start_y = corner_boxes["TR"][3]  # TR下边界
                right_end_y = corner_boxes["BR"][1]    # BR上边界
                
                # 重新计算各边实际长度和厚度
                L_top_actual = top_end_x - top_start_x
                L_bottom_actual = bottom_end_x - bottom_start_x
                L_left_actual = left_end_y - left_start_y
                L_right_actual = right_end_y - right_start_y
                
                # 基于实际长度重新计算厚度
                if L_top_actual > 0 and b0 > 0:
                    bw_top = int(round(h0 * (L_top_actual / n) / b0))
                if L_bottom_actual > 0 and b0 > 0:
                    bw_bottom = int(round(h0 * (L_bottom_actual / n) / b0))
                if L_left_actual > 0 and b0 > 0:
                    bw_left = int(round(h0 * (L_left_actual / n) / b0))
                if L_right_actual > 0 and b0 > 0:
                    bw_right = int(round(h0 * (L_right_actual / n) / b0))

                self.logger.debug(f"[角框对齐] {which} 使用角框坐标: top=({top_start_x},{top_end_x}), left=({left_start_y},{left_end_y})")
                self.logger.debug(f"[角框对齐] {which} 重算厚度: top={bw_top}, bottom={bw_bottom}, left={bw_left}, right={bw_right}")
                # 同步：角框对齐后的实际步长B（L_actual/n）
                B_actual_map = {
                    "top":    (L_top_actual / float(n)) if n else 0.0,
                    "bottom": (L_bottom_actual / float(n)) if n else 0.0,
                    "left":   (L_left_actual / float(n)) if n else 0.0,
                    "right":  (L_right_actual / float(n)) if n else 0.0,
                }
            else:
                # 无角框坐标时，使用基于避让后的理论长度
                B_actual_map = {
                    "top":    (L_top / float(n)) if n else 0.0,
                    "bottom": (L_bottom / float(n)) if n else 0.0,
                    "left":   (L_left / float(n)) if n else 0.0,
                    "right":  (L_right / float(n)) if n else 0.0,
                }
                # 计算每条边的实际起止坐标（传统方式）
                top_start_x = L + top_dx_left
                top_end_x = R - top_dx_right
                
                bottom_start_x = L + bottom_dx_left
                bottom_end_x = R - bottom_dx_right
                
                left_start_y = T + left_dy_top
                left_end_y = B - left_dy_bottom
                
                right_start_y = T + right_dy_top
                right_end_y = B - right_dy_bottom
            
            # 保持兜底的统一坐标（向后兼容）
            start_x = L + dx_left
            end_x   = R - dx_right
            start_y = T + dy_top
            end_y   = B - dy_bottom

            # 审计函数：检查每个边的几何参数和实际效果
            def _audit_edge(side_name, L_axis, expected_bw, actual_region):
                """审计单边的几何参数和实际效果"""
                if L_axis <= 0 or n <= 0:
                    return
                    
                # 获取实际region尺寸
                actual_w, actual_h = actual_region.size if actual_region else (0, 0)
                
                self.logger.info(f"[Fixed‑N/region] {which}.{side_name}  box_w={L_axis}, expected_bw={expected_bw}, region=({actual_w}, {actual_h})")
                
                # 检查厚度是否符合预期
                if not preserve_thickness and abs(actual_h - expected_bw) > 2:
                    self.logger.warning(
                        f"[Fixed‑N告警] {which}.{side_name} 厚度偏差 | 期望={expected_bw}px, "
                        f"实际={actual_h}px, 偏差={actual_h-expected_bw:+.1f}px"
                    )

            self.logger.info(f"[Fixed‑N] {which} 基准: canvas=({L},{T},{R},{B}), inset={inset}, bleed={L0}")
            self.logger.info(f"[Fixed‑N] {which} 避让: dx=({dx_left},{dx_right}), dy=({dy_top},{dy_bottom})")

            # === 顶边：独立参数region_canvas ===
            if L_top > 0 and n > 0:
                region_top = self._compose_region_horizontal(unit_rgba, L_top, bw_top, n, keep_thickness=False, 
                                                             lock_first=True, step_px=L_top/n)
                _audit_edge("top", L_top, bw_top, region_top)
                box_top = (top_start_x, T, top_end_x, T + bw_top)
                self.logger.info(f"[Fixed‑N/region] {which}.top  box={box_top}, region=({L_top}, {bw_top})")
                self.logger.info(f"[Fixed‑N] {which}.top offsets: left={top_dx_left}, right={top_dx_right}")
                canvas.paste(region_top, (top_start_x, T), region_top)

            # === 底边：独立参数region_canvas ===
            if L_bottom > 0 and n > 0:
                region_bottom = self._compose_region_horizontal(unit_rgba, L_bottom, bw_bottom, n, keep_thickness=False,
                                                                lock_first=True, step_px=L_bottom/n)
                _audit_edge("bottom", L_bottom, bw_bottom, region_bottom)
                # 旋转保持朝向（等价于逐块旋转180°）
                region_bottom = region_bottom.transpose(Image.Transpose.ROTATE_180)
                box_bottom = (bottom_start_x, B - bw_bottom, bottom_end_x, B)
                self.logger.info(f"[Fixed‑N/region] {which}.bottom box={box_bottom}, region=({L_bottom}, {bw_bottom})")
                self.logger.info(f"[Fixed‑N] {which}.bottom offsets: left={bottom_dx_left}, right={bottom_dx_right}")
                canvas.paste(region_bottom, (bottom_start_x, B - bw_bottom), region_bottom)

            # === 左边：独立参数region_canvas ===
            if L_left > 0 and n > 0:
                region_left = self._compose_region_horizontal(unit_rgba, L_left, bw_left, n, keep_thickness=False,
                                                              lock_first=True, step_px=L_left/n)
                _audit_edge("left", L_left, bw_left, region_left)
                region_left = region_left.transpose(Image.Transpose.ROTATE_90)
                box_left = (L, left_start_y, L + bw_left, left_end_y)
                self.logger.info(f"[Fixed‑N/region] {which}.left  box={box_left}, region=({L_left}, {bw_left})")
                self.logger.info(f"[Fixed‑N] {which}.left offsets: top={left_dy_top}, bottom={left_dy_bottom}")
                canvas.paste(region_left, (L, left_start_y), region_left)

            # === 右边：独立参数region_canvas ===
            if L_right > 0 and n > 0:
                region_right = self._compose_region_horizontal(unit_rgba, L_right, bw_right, n, keep_thickness=False,
                                                               lock_first=True, step_px=L_right/n)
                _audit_edge("right", L_right, bw_right, region_right)
                region_right = region_right.transpose(Image.Transpose.ROTATE_270)
                box_right = (R - bw_right, right_start_y, R, right_end_y)
                self.logger.info(f"[Fixed‑N/region] {which}.right box={box_right}, region=({L_right}, {bw_right})")
                self.logger.info(f"[Fixed‑N] {which}.right offsets: top={right_dy_top}, bottom={right_dy_bottom}")
                canvas.paste(region_right, (R - bw_right, right_start_y), region_right)

            # 🔧 关键修复：计算条带实际厚度并回写给角花使用
            # 计算各边最终厚度（与条带完全一致）
            h_pre = unit_rgba.height
            B_pre = getattr(layout, f"{which}_step_px", unit_rgba.width)
            
# === 回写本层条带厚度（按边）供角花对齐使用 ===
            bw_map = {
                "top": bw_top,
                "right": bw_right,
                "bottom": bw_bottom,
                "left": bw_left,
            }
            setattr(layout, f"{which}_bw_per_edge_px", bw_map)

            # 回写本层实际步长B（按边，来自条带真正在用的 L/n）供角花严格按公式使用
            setattr(layout, f"{which}_B_actual_per_edge_px", B_actual_map)
            self.logger.debug(f"[{which}] 回写步长B per-edge(实际): { {k: round(v,1) for k,v in B_actual_map.items()} }")
            
            # 兼容旧逻辑：保留平均值（有些地方可能还用得到）
            avg_bw = int(round(sum(bw_map.values()) / 4))
            setattr(layout, f"{which}_edge_bw_px", avg_bw)
            
            self.logger.debug(f"[{which}] 回写条带厚度 per-edge: {bw_map}，avg={avg_bw}")
            
            self.logger.info(f"[Fixed‑N] {which} 完成: n={n}, L_top={L_top}, L_left={L_left}, bw_top={bw_top}, bw_left={bw_left}")
            return canvas
        except Exception as e:
            self.logger.error(f"{which} Fixed‑N + region 渲染失败: {e}")
            return canvas
    
    def _tile_edge_units(self, canvas: Image.Image, unit: Image.Image, edge_info: dict, n_units: int, step: int):
        """在边上铺设单元"""
        x1, y1, x2, y2 = edge_info["span"]
        direction = edge_info["direction"]
        
        for i in range(n_units):
            if direction == "horizontal":
                paste_x = x1 + i * step
                paste_y = y1
            else:
                paste_x = x1
                paste_y = y1 + i * step
                
            canvas.paste(unit, (paste_x, paste_y), unit)

    def render_borders(
        self,
        canvas: Image.Image,
        pattern_path: str,
        unit_box: UnitBox,
        layout_solution: LayoutSolution,
        canvas_size_px: int,
        bleed_px: int,
        inner_border_width_px: int,
        border_type: str = "outer",
        tile_mode: str = "straight",
        fill_mode: str = "whole_units",
        align: str = "center",
        bg_color: Tuple[int, int, int] = (255, 255, 255),
    ) -> Image.Image:
        """
        渲染边框（外/内）- 直排 & 无裁切
        
        【注意】这是旧方案（用 S 截断边），新方案请使用 render_edges_with_avoidance。
        旧方案使用 corner_eff_px(S) 来截短边长，可能导致精度问题和缝隙。
        """
        try:
            pattern_img = Image.open(pattern_path).convert("RGBA")

            # 计算边界参数
            if border_type == "outer":
                border_width_px = layout_solution.outer_border_width_px
                corner_eff_px = layout_solution.outer_corner_side_px  # 🔧 使用新字段
                # 外边框从出血线内开始，保持2cm出血区域
                outer_margin = bleed_px  # 从出血线内开始
                inner_margin = bleed_px + border_width_px  # 外边框内边缘
                # 外边行数沿用求解器结果
                base_row_count = layout_solution.row_count
            elif border_type == "inner":
                border_width_px = inner_border_width_px
                corner_eff_px = layout_solution.inner_corner_side_px  # 🔧 使用新字段
                # 内边框位于外边框内侧+出血区
                outer_margin = layout_solution.outer_border_width_px + bleed_px
                inner_margin = outer_margin + border_width_px
                # 内边行数按厚度自适配（禁止裁切）
                base_row_count = 99999  # 后面会按厚度上限裁成能放下的行数
            elif border_type == "border3":
                border_width_px = layout_solution.border3_width_px
                corner_eff_px = getattr(layout_solution, "border3_corner_side_px", 0)  # 🔧 统一使用 *_corner_side_px
                # 第三层边框位于内边框内侧
                outer_margin = layout_solution.outer_border_width_px + inner_border_width_px + bleed_px
                inner_margin = outer_margin + border_width_px
                # 第三层边框行数按厚度自适配
                base_row_count = 99999
            elif border_type == "border4":
                border_width_px = layout_solution.border4_width_px
                corner_eff_px = getattr(layout_solution, "border4_corner_side_px", 0)  # 🔧 统一使用 *_corner_side_px
                # 第四层边框位于第三层边框内侧
                outer_margin = layout_solution.outer_border_width_px + inner_border_width_px + layout_solution.border3_width_px + bleed_px
                inner_margin = outer_margin + border_width_px
                # 第四层边框行数按厚度自适配
                base_row_count = 99999
            else:
                raise ValueError(f"不支持的边框类型: {border_type}")

            # 单元只做缩放，不叠行
            scaled_unit = self.create_scaled_unit(
                pattern_img, unit_box, layout_solution.scale_factor
            )

            # 渲染四条边
            for border_name, rotation in [("top", 0), ("right", -90), ("bottom", 180), ("left", 90)]:
                region = self._calculate_border_region(
                    border_name, canvas_size_px, outer_margin, inner_margin, corner_eff_px, 
                    border_type, inner_border_width_px
                )
                if not region:
                    continue

                region_w = region[2] - region[0]
                region_h = region[3] - region[1]
                horizontal = border_name in ("top", "bottom")
                thickness_limit = region_h if horizontal else region_w

                # 非外边框：独立缩放策略，优先保证完整显示
                if border_type in ["inner", "border3", "border4"]:
                    # 内层边框使用独立的缩放计算，优先保证单行完整显示
                    # 预留一些边距，确保不会紧贴边界
                    safe_thickness = thickness_limit * 0.95  # 预留5%边距
                    scale_for_this_side = min(
                        layout_solution.scale_factor,  # 不超过外边框的缩放
                        safe_thickness / float(unit_box.height)  # 基于厚度限制计算
                    )
                    scale_for_this_side = max(0.1, scale_for_this_side)  # 最小缩放限制
                else:
                    scale_for_this_side = layout_solution.scale_factor

                # 单元缩放后再旋转
                scaled_unit_local = self.create_scaled_unit(pattern_img, unit_box, scale_for_this_side)
                unit = scaled_unit_local.rotate(rotation, expand=True) if rotation else scaled_unit_local

                # 旋转后基于厚度维度重新计算行数（禁止超过厚度）
                unit_thickness_after = unit.height if horizontal else unit.width
                rows_fit = max(1, thickness_limit // max(1, unit_thickness_after))
                
                # 根据边框类型从配置读取行数上限
                if border_type == "outer":
                    max_rows = getattr(layout_solution, 'outer_border_rows', 1)
                elif border_type == "inner": 
                    max_rows = getattr(layout_solution, 'inner_border_rows', 1)
                elif border_type == "border3":
                    max_rows = getattr(layout_solution, 'border3_rows', 1)
                elif border_type == "border4":
                    max_rows = getattr(layout_solution, 'border4_rows', 1)
                else:
                    max_rows = 1

                if border_type in ["inner", "border3", "border4"]:
                    # 内层边框：使用配置的行数，但确保能完整显示
                    rows = max(1, min(max_rows, int(rows_fit)))
                    
                    # 额外安全检查：确保总厚度不超出区域
                    total_thickness = rows * unit_thickness_after
                    if total_thickness > thickness_limit:
                        rows = max(1, int(thickness_limit // unit_thickness_after))
                else:
                    # 外边框使用求解器的行数建议，但不超过配置的上限
                    rows = max(1, min(max_rows, min(base_row_count, int(rows_fit))))

                # 【关键修复】整单元对齐：调整区域以避免截断单元
                unit_len = unit.width if horizontal else unit.height
                region_len = region_w if horizontal else region_h
                if unit_len <= 0:
                    continue
                
                # 计算能容纳的完整单元数
                n = max(1, int(region_len // unit_len))
                
                # 根据fill_mode和align参数调整区域以避免截断
                if fill_mode == "whole_units":
                    # 调整区域长度为单元长度的整数倍
                    adjusted_len = n * unit_len
                    len_diff = region_len - adjusted_len
                    
                    if align == "center":
                        # 居中对齐：两边均分多余空间
                        margin_start = len_diff // 2
                        margin_end = len_diff - margin_start
                        if horizontal:
                            region = (region[0] + margin_start, region[1], 
                                    region[2] - margin_end, region[3])
                            region_w = region[2] - region[0]
                        else:
                            region = (region[0], region[1] + margin_start, 
                                    region[2], region[3] - margin_end)
                            region_h = region[3] - region[1]
                    elif align == "left" or align == "top":
                        # 左/上对齐：多余空间放在右/下侧
                        if horizontal:
                            region = (region[0], region[1], 
                                    region[0] + adjusted_len, region[3])
                            region_w = region[2] - region[0]
                        else:
                            region = (region[0], region[1], 
                                    region[2], region[1] + adjusted_len)
                            region_h = region[3] - region[1]
                    elif align == "right" or align == "bottom":
                        # 右/下对齐：多余空间放在左/上侧
                        if horizontal:
                            region = (region[2] - adjusted_len, region[1], 
                                    region[2], region[3])
                            region_w = region[2] - region[0]
                        else:
                            region = (region[0], region[3] - adjusted_len, 
                                    region[2], region[3])
                            region_h = region[3] - region[1]

                # 使用误差扩散式对齐创建边框带
                target_length = region_w if horizontal else region_h
                band = self._compose_band(unit, rows, target_length, horizontal)
                x_offset = (region_w - band.width) // 2
                y_offset = (region_h - band.height) // 2

                # 区域内贴图（自动裁剪）- 边框图层保持透明背景，只渲染图案
                region_canvas = Image.new("RGBA", (region_w, region_h), (0, 0, 0, 0))
                region_canvas.paste(band, (x_offset, y_offset), band)
                canvas.paste(region_canvas, (region[0], region[1]), region_canvas)

            return canvas

        except Exception as e:
            print(f"[警告] 边框渲染失败: {e}")
            return canvas

    def create_scaled_unit(
        self,
        pattern_img: Image.Image,
        unit_box: UnitBox,
        scale_factor: float
    ) -> Image.Image:
        """仅等比缩放单元，不做叠行。支持极端缩放。"""
        # 添加缩放因子范围保护
        scale_factor = max(0.01, min(10.0, scale_factor))  # 限制在0.01-10倍之间
        
        x1 = unit_box.x_offset
        y1 = 0
        x2 = min(x1 + unit_box.width, pattern_img.width)
        y2 = min(unit_box.height, pattern_img.height)
        unit = pattern_img.crop((x1, y1, x2, y2))
        new_w = max(1, int(unit_box.width * scale_factor))  # 确保最小1像素
        new_h = max(1, int(unit_box.height * scale_factor))
        return unit.resize((new_w, new_h), Image.Resampling.LANCZOS)



    def _compose_band(
        self,
        unit: Image.Image,
        rows: int,
        target_length: int,
        horizontal: bool
    ) -> Image.Image:
        """
        使用误差扩散式对齐创建边框带 - 专家方案
        确保最后一个砖块完美对齐到目标长度，消除接缝
        """
        unit_step = unit.width if horizontal else unit.height
        
        # 使用误差扩散算法计算位置
        positions = self._justified_positions(0, target_length, unit_step)
        n = len(positions)
        
        if horizontal:
            # 创建单行纹理
            row_tex = Image.new("RGBA", (target_length, unit.height), (0, 0, 0, 0))
            for pos in positions:
                # 确保不超出边界
                if pos + unit.width <= target_length:
                    row_tex.paste(unit, (pos, 0), unit)
                else:
                    # 裁剪最后一块以适应边界
                    crop_width = target_length - pos
                    if crop_width > 0:
                        cropped_unit = unit.crop((0, 0, crop_width, unit.height))
                        row_tex.paste(cropped_unit, (pos, 0), cropped_unit)
            
            # 复制多行
            band = Image.new("RGBA", (target_length, unit.height * rows), (0, 0, 0, 0))
            for r in range(rows):
                band.paste(row_tex, (0, r * unit.height), row_tex)
            return band
        else:
            # 创建单列纹理
            col_tex = Image.new("RGBA", (unit.width, target_length), (0, 0, 0, 0))
            for pos in positions:
                # 确保不超出边界
                if pos + unit.height <= target_length:
                    col_tex.paste(unit, (0, pos), unit)
                else:
                    # 裁剪最后一块以适应边界
                    crop_height = target_length - pos
                    if crop_height > 0:
                        cropped_unit = unit.crop((0, 0, unit.width, crop_height))
                        col_tex.paste(cropped_unit, (0, pos), cropped_unit)
            
            # 复制多列
            band = Image.new("RGBA", (unit.width * rows, target_length), (0, 0, 0, 0))
            for c in range(rows):
                band.paste(col_tex, (c * unit.width, 0), col_tex)
            return band

    def _calculate_border_region(
        self,
        border_name: str,
        canvas_size_px: int,
        outer_margin: int,
        inner_margin: int,
        corner_eff_px: int,
        border_type: str = "outer",
        inner_border_width_px: int = None
    ) -> Optional[Tuple[int, int, int, int]]:
        """计算边框区域，外边框延续到角落边缘，内边框避开角落。"""
        
        if border_type == "outer":
            # 【关键修复】外边框：避开角空白区域，不在角落上贴图
            if border_name == "top":
                x1 = outer_margin + corner_eff_px  # 避开左上角空白
                y1 = outer_margin
                x2 = canvas_size_px - outer_margin - corner_eff_px  # 避开右上角空白
                y2 = inner_margin
            elif border_name == "bottom":
                x1 = outer_margin + corner_eff_px  # 避开左下角空白
                y1 = canvas_size_px - inner_margin
                x2 = canvas_size_px - outer_margin - corner_eff_px  # 避开右下角空白
                y2 = canvas_size_px - outer_margin
            elif border_name == "left":
                x1 = outer_margin
                y1 = outer_margin + corner_eff_px  # 避开左上角空白
                x2 = inner_margin
                y2 = canvas_size_px - outer_margin - corner_eff_px  # 避开左下角空白
            elif border_name == "right":
                x1 = canvas_size_px - inner_margin
                y1 = outer_margin + corner_eff_px  # 避开右上角空白
                x2 = canvas_size_px - outer_margin
                y2 = canvas_size_px - outer_margin - corner_eff_px  # 避开右下角空白
            else:
                return None
        elif border_type in ["inner", "border3", "border4"]:
            # 内层边框：在外层边框内侧，使用正确的坐标系统
            # outer_margin 是当前边框的外边缘
            # inner_margin 是当前边框的内边缘
            border_outer_edge = outer_margin  # 当前边框的外边缘
            
            # 计算当前边框的宽度
            if border_type == "inner":
                border_width = inner_border_width_px if inner_border_width_px is not None else self.cm_to_px(6)
            elif border_type == "border3":
                # 对于border3，outer_margin已经正确设置，直接使用inner_margin - outer_margin
                border_width = inner_margin - outer_margin
            elif border_type == "border4":
                # 对于border4，outer_margin已经正确设置，直接使用inner_margin - outer_margin
                border_width = inner_margin - outer_margin
            else:
                border_width = self.cm_to_px(6)  # 默认值
                
            border_inner_edge = border_outer_edge + border_width  # 当前边框的内边缘
            
            # 使用当前边框专门的角空白尺寸
            current_corner_px = corner_eff_px
            
            if border_name == "top":
                x1 = border_outer_edge + current_corner_px
                y1 = border_outer_edge
                x2 = canvas_size_px - border_outer_edge - current_corner_px
                y2 = border_inner_edge
            elif border_name == "bottom":
                x1 = border_outer_edge + current_corner_px
                y1 = canvas_size_px - border_inner_edge
                x2 = canvas_size_px - border_outer_edge - current_corner_px
                y2 = canvas_size_px - border_outer_edge
            elif border_name == "left":
                x1 = border_outer_edge
                y1 = border_outer_edge + current_corner_px
                x2 = border_inner_edge
                y2 = canvas_size_px - border_outer_edge - current_corner_px
            elif border_name == "right":
                x1 = canvas_size_px - border_inner_edge
                y1 = border_outer_edge + current_corner_px
                x2 = canvas_size_px - border_outer_edge
                y2 = canvas_size_px - border_outer_edge - current_corner_px
            else:
                return None
        else:
            # 未知的边框类型
            return None
                
        if x2 <= x1 or y2 <= y1:
            return None
        return (x1, y1, x2, y2)

    def render_corner_blanks(
        self,
        canvas: Image.Image,
        canvas_size_px: int,
        bleed_px: int,
        outer_border_width_px: int,
        inner_border_width_px: int,
        outer_corner_eff_px: int,
        inner_corner_eff_px: int,
        border3_corner_eff_px: int = 0,
        border4_corner_eff_px: int = 0,
        # ✅ 新增：第3/4圈的厚度参数
        border3_width_px: int = 0,
        border4_width_px: int = 0,
        bg_color: Tuple[int, int, int] = (255, 255, 255),
        fill_corners: bool = True
    ) -> Image.Image:
        """渲染角空白区域，只在四个角的重叠部分创建空白"""
        # 使用统一的颜色格式验证方法
        bg_color = self.normalize_color_format(bg_color, (255, 255, 255))
        
        # 创建一个画布副本来绘制角空白区域
        corner_canvas = canvas.copy()
        draw = ImageDraw.Draw(corner_canvas)
        
        # 🔧 新的分层角空白处理逻辑：每层在自己的正确位置挖洞

        def _quad_boxes(margin: int, eff: int):
            """生成四个角的小正方形区域"""
            if eff <= 0:
                return []
            L = margin
            T = margin
            R = canvas_size_px - margin
            B = canvas_size_px - margin
            return [
                (L, T, L + eff, T + eff),            # TL
                (R - eff, T, R, T + eff),            # TR
                (L, B - eff, L + eff, B),            # BL
                (R - eff, B - eff, R, B),            # BR
            ]

        # 🔧 各层的margin（锚点）——关键修复：每层用自己的外缘偏移量
        outer_margin  = bleed_px
        inner_margin  = bleed_px + outer_border_width_px
        b3_margin     = inner_margin + inner_border_width_px
        b4_margin     = b3_margin + border3_width_px

        # 生成每层四个角的小正方形区域
        layers = [
            ("outer",  outer_margin, outer_corner_eff_px),
            ("inner",  inner_margin, inner_corner_eff_px),
            ("border3", b3_margin,   border3_corner_eff_px),
            ("border4", b4_margin,   border4_corner_eff_px),
        ]
        
        # 根据fill_corners参数决定是否填充角空白区域
        if fill_corners:
            for name, margin, eff in layers:
                if eff <= 0:
                    continue
                boxes = _quad_boxes(margin, eff)
                for box in boxes:
                    draw.rectangle(box, fill=bg_color)
                self.logger.info(
                    f"[CornerBlank] {name}: margin={margin}, S(=eff)={eff}, "
                    f"TL={boxes[0]}, TR={boxes[1]}, BL={boxes[2]}, BR={boxes[3]}"
                )
        else:
            self.logger.debug("跳过角空白填充（图层分离模式）")

        return corner_canvas
