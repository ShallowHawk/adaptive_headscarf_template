# -*- coding: utf-8 -*-
"""
AdaptiveHeadscarfTemplate - 自适应头巾模板系统（修正版）
- 外/内边框与多层边框、角花、中心区域等统一调度与渲染
- 与工程内的 BorderRenderer / CornerRenderer / CenterLayoutManager / PatternAnalyzer / PSD 导出器配合
"""

from PIL import Image
from typing import Dict, Optional, Tuple
from dataclasses import dataclass
import json
import os
import copy

# 日志系统
try:
    from .logger_manager import get_module_logger, performance_monitor, log_exceptions, get_logger_manager
except ImportError:
    from logger_manager import get_module_logger, performance_monitor, log_exceptions, get_logger_manager

# 模块依赖
try:
    from .pattern_analyzer import PatternAnalyzer, UnitBox
    from .adaptive_layout_solver import AdaptiveLayoutSolver, LayoutSolution
    from .border_renderer import BorderRenderer
    from .corner_renderer import CornerRenderer
    from .center_layout_manager import CenterLayoutManager, GridElementConfig
except ImportError:
    from pattern_analyzer import PatternAnalyzer, UnitBox
    from adaptive_layout_solver import AdaptiveLayoutSolver, LayoutSolution
    from border_renderer import BorderRenderer
    from corner_renderer import CornerRenderer
    from center_layout_manager import CenterLayoutManager, GridElementConfig


# =========================
# 配置对象
# =========================

@dataclass
class AdaptiveTemplateConfig:
    # 画布与分辨率
    canvas_size_cm: float = 110
    bleed_width_cm: float = 2
    dpi: int = 300

    # 外边框排数/缩放范围等
    desired_rows: int = 1
    scale_range: Tuple[float, float] = (0.5, 2.0)

    # 角区留白与内边框
    outer_corner_blank_cm: float = 15
    inner_corner_blank_cm: float = 6
    inner_border_mode: str = "fixed_cm"
    inner_border_width_cm: float = 6

    # 中心区域与网格
    min_center_cm: float = 50
    grid_baseline_cm: float = 64

    # 素材路径
    border_pattern_path: Optional[str] = None
    inner_border_pattern_path: Optional[str] = None
    background_pattern_path: Optional[str] = None

    # 中心小元素
    grid_elements: Optional[GridElementConfig] = None
    background_color: Tuple[int, int, int] = (255, 255, 255)

    # （可选）手动覆盖单元周期
    manual_override_enabled: bool = False
    manual_unit_width: Optional[int] = None
    manual_x_offset: Optional[int] = None

    # 铺排模式（保留占位，底层已实现“整块对齐、无裁切”）
    outer_tile_mode: str = "straight"
    inner_tile_mode: str = "straight"

    # 第三/四层边框
    border3_pattern_path: Optional[str] = None
    border3_width_cm: float = 6.0
    border3_tile_mode: str = "straight"

    border4_pattern_path: Optional[str] = None
    border4_width_cm: float = 6.0
    border4_tile_mode: str = "straight"

    # 边框整块铺排策略
    border_fill_mode: str = "whole_units"
    border_align: str = "center"

    # 缩放控制
    scale_mode: str = "auto"  # "auto" | "manual"
    manual_scale_factor: Optional[float] = None

    # 多行边框行数
    outer_border_rows: int = 1
    inner_border_rows: int = 1
    border3_rows: int = 1
    border4_rows: int = 1

    # 角花配置
    scale_authority: str = "border"                    # "border" | "corner"
    outer_corner_asset_path: Optional[str] = None
    inner_corner_asset_path: Optional[str] = None
    border3_corner_asset_path: Optional[str] = None
    border4_corner_asset_path: Optional[str] = None
    outer_corner_units_hint: int = 1
    inner_corner_units_hint: int = 1
    border3_corner_units_hint: int = 1
    border4_corner_units_hint: int = 1
    snap_to_unit: bool = True
    rotation_strategy: str = "rotate"                  # "rotate" | "mirror"

    # 高级：单位来源与角臂长度
    unit_size_source: str = "whole_image"              # "whole_image" | "manual"
    manual_unit_w_raw: Optional[int] = None
    manual_unit_h_raw: Optional[int] = None
    user_scale_factor: float = 1.0
    corner_arm_tiles_x: int = 1
    corner_arm_tiles_y: int = 1
    show_corners: bool = True
    fill_corner_blanks: bool = False
    unified_inner_outer_scale: bool = False

    # 新增：整数拼接与容错（布局求解器内部使用）
    integer_join: bool = False
    border_overlap_px: int = 0    # 注意：当前 BorderRenderer 并不接收此参数，此处仅做记录
    corner_trim_alpha: bool = True

    # 新增：固定条数模式配置
    tile_count_mode: str = "auto"  # "auto" | "fixed_n"
    outer_tiles_per_edge: int = 10  # 外层每边条带数量
    inner_tiles_per_edge: int = 10  # 内层每边条带数量
    border3_tiles_per_edge: int = 10  # 第三层每边条带数量
    border4_tiles_per_edge: int = 10  # 第四层每边条带数量
    preserve_thickness: bool = False  # 保持素材厚度（只切向缩放）- 默认等比缩放以避免图案拉伸


# =========================
# 主模板类
# =========================

class AdaptiveHeadscarfTemplate:
    def __init__(self, config: AdaptiveTemplateConfig):
        self.config = config

        # 日志
        self.logger = get_module_logger('template')
        self.logger.info("初始化 AdaptiveHeadscarfTemplate")
        self.logger.debug(
            f"配置: canvas={config.canvas_size_cm}cm, dpi={config.dpi}, bg=RGB{config.background_color}"
        )

        # 子模块
        self.pattern_analyzer = PatternAnalyzer()                       # 简化的“整图即单元”方案（兼容接口）  # noqa
        self.layout_solver = AdaptiveLayoutSolver()
        self.border_renderer = BorderRenderer()                          # 专家式边框铺排（整块对齐、误差扩散）  # noqa
        self.corner_renderer = CornerRenderer()                          # 角花统一渲染器  # noqa
        self.center_manager = CenterLayoutManager(dpi=config.dpi)

        # 向布局求解器同步基础配置
        self.layout_solver.update_config(
            canvas_size_cm=config.canvas_size_cm,
            bleed_width_cm=config.bleed_width_cm,
            outer_corner_blank_cm=config.outer_corner_blank_cm,
            inner_corner_blank_cm=config.inner_corner_blank_cm,
            inner_border_width_cm=config.inner_border_width_cm,
            border3_width_cm=config.border3_width_cm,
            border4_width_cm=config.border4_width_cm,
            min_center_cm=config.min_center_cm,
            scale_range=config.scale_range,
            dpi=config.dpi,
        )

        # 缓存
        self._outer_unit_box: Optional[UnitBox] = None
        self._inner_unit_box: Optional[UnitBox] = None
        self._border3_unit_box: Optional[UnitBox] = None
        self._border4_unit_box: Optional[UnitBox] = None
        self._layout_solution_cache: Optional[LayoutSolution] = None

    # ---------- 工具换算 ----------

    def cm_to_px(self, cm: float, dpi: Optional[int] = None) -> int:
        d = dpi if dpi is not None else self.config.dpi
        return int(round(cm * d / 2.54))

    def _target_canvas_px(self, dpi: Optional[int] = None) -> int:
        return self.cm_to_px(self.config.canvas_size_cm, dpi)

    # ---------- 单元分析（整图即单元，或手动覆盖） ----------

    def _analyze_outer_unit(self, force: bool = False) -> UnitBox:
        if self._outer_unit_box is None or force:
            if not self.config.border_pattern_path or not os.path.exists(self.config.border_pattern_path):
                raise FileNotFoundError("外边框素材不存在")

            if self.config.manual_override_enabled and self.config.manual_unit_width and self.config.manual_x_offset is not None:
                pattern_img = Image.open(self.config.border_pattern_path)
                w0, h0 = pattern_img.size
                self._outer_unit_box = UnitBox(
                    width=self.config.manual_unit_width,
                    height=h0,
                    x_offset=self.config.manual_x_offset,
                    image_width=w0,
                    image_height=h0,
                    confidence=0.95,
                    candidates=[],
                    method="manual_override"
                )
            else:
                # 整图即单元
                outer_image = Image.open(self.config.border_pattern_path)
                w0, h0 = outer_image.size
                self._outer_unit_box = UnitBox(
                    width=w0,
                    height=h0,
                    x_offset=0,
                    image_width=w0,
                    image_height=h0,
                    confidence=1.0,
                    candidates=[],
                    method="outer_border_whole_image"
                )
        return self._outer_unit_box

    def _analyze_inner_unit(self, force: bool = False) -> Optional[UnitBox]:
        """
        内边框如提供素材则分析，否则返回 None（表示不使用单独内边素材）。
        """
        if not self.config.inner_border_pattern_path:
            return None
        if self._inner_unit_box is None or force:
            if not os.path.exists(self.config.inner_border_pattern_path):
                raise FileNotFoundError("内边框素材不存在")
            inner_image = Image.open(self.config.inner_border_pattern_path)
            w0, h0 = inner_image.size
            self._inner_unit_box = UnitBox(
                width=w0,
                height=h0,
                x_offset=0,
                image_width=w0,
                image_height=h0,
                confidence=1.0,
                candidates=[],
                method="inner_border_whole_image"
            )
        return self._inner_unit_box

    def _analyze_border3_unit(self, force: bool = False) -> Optional[UnitBox]:
        """
        第三层边框如提供素材则分析，否则返回 None。
        """
        if not self.config.border3_pattern_path:
            return None
        if self._border3_unit_box is None or force:
            if not os.path.exists(self.config.border3_pattern_path):
                raise FileNotFoundError("第三层边框素材不存在")
            img = Image.open(self.config.border3_pattern_path)
            w0, h0 = img.size
            self._border3_unit_box = UnitBox(
                width=w0,
                height=h0,
                x_offset=0,
                image_width=w0,
                image_height=h0,
                confidence=1.0,
                candidates=[],
                method="border3_whole_image"
            )
        return self._border3_unit_box

    def _analyze_border4_unit(self, force: bool = False) -> Optional[UnitBox]:
        """
        第四层边框如提供素材则分析，否则返回 None。
        """
        if not self.config.border4_pattern_path:
            return None
        if self._border4_unit_box is None or force:
            if not os.path.exists(self.config.border4_pattern_path):
                raise FileNotFoundError("第四层边框素材不存在")
            img = Image.open(self.config.border4_pattern_path)
            w0, h0 = img.size
            self._border4_unit_box = UnitBox(
                width=w0,
                height=h0,
                x_offset=0,
                image_width=w0,
                image_height=h0,
                confidence=1.0,
                candidates=[],
                method="border4_whole_image"
            )
        return self._border4_unit_box

    # ---------- 计算布局 ----------

    def solve_layout(self, force_resolve: bool = False) -> LayoutSolution:
        if self._layout_solution_cache is None or force_resolve:
            self.logger.debug("=== 布局求解开始 ===")

            # 画布规模合理性检查
            self._validate_canvas_size()

# 现有：outer 单元
            outer_unit = self._analyze_outer_unit()
            self.logger.debug(f"外边框单元: {outer_unit}")

            # 新增：其他层的单元（有素材才分析）
            inner_unit = self._analyze_inner_unit() if getattr(self.config, "inner_border_pattern_path", None) else None
            border3_unit = self._analyze_border3_unit() if getattr(self.config, "border3_pattern_path", None) else None
            border4_unit = self._analyze_border4_unit() if getattr(self.config, "border4_pattern_path", None) else None

            self.logger.debug(f"[Unit] outer={getattr(outer_unit,'width',None)}x{getattr(outer_unit,'height',None)}, "
                              f"inner={getattr(inner_unit,'width',None)}x{getattr(inner_unit,'height',None)}, "
                              f"b3={getattr(border3_unit,'width',None)}x{getattr(border3_unit,'height',None)}, "
                              f"b4={getattr(border4_unit,'width',None)}x{getattr(border4_unit,'height',None)}")

            # 手动缩放参数（可选）
            manual_scale = self.config.manual_scale_factor if self.config.scale_mode == "manual" else None

            # 将 3/4 层角花素材路径透传给求解器（若其支持）
            self.layout_solver.border3_corner_asset_path = getattr(self.config, "border3_corner_asset_path", None)
            self.layout_solver.border4_corner_asset_path = getattr(self.config, "border4_corner_asset_path", None)

            # 求解布局
            self._layout_solution_cache = self.layout_solver.solve_adaptive_layout(
                unit_box=outer_unit,
                # 新增：为每层传入自己的单元
                inner_unit_box=inner_unit,
                border3_unit_box=border3_unit,
                border4_unit_box=border4_unit,
                # 下面保持原有参数...
                desired_rows=self.config.desired_rows,
                scale_range=self.config.scale_range,
                inner_border_mode=self.config.inner_border_mode,
                manual_scale_factor=manual_scale,
                outer_border_rows=self.config.outer_border_rows,
                inner_border_rows=self.config.inner_border_rows,
                border3_rows=self.config.border3_rows,
                border4_rows=self.config.border4_rows,
                # 角参数
                scale_authority=self.config.scale_authority,
                outer_corner_asset_path=self.config.outer_corner_asset_path,
                inner_corner_asset_path=self.config.inner_corner_asset_path,
                outer_corner_units_hint=self.config.outer_corner_units_hint,
                inner_corner_units_hint=self.config.inner_corner_units_hint,
                border3_corner_units_hint=getattr(self.config, "border3_corner_units_hint", 1),
                border4_corner_units_hint=getattr(self.config, "border4_corner_units_hint", 1),
                snap_to_unit=self.config.snap_to_unit,
                rotation_strategy=self.config.rotation_strategy,
                # 单位/角臂
                unit_size_source=self.config.unit_size_source,
                manual_unit_w_raw=self.config.manual_unit_w_raw,
                manual_unit_h_raw=self.config.manual_unit_h_raw,
                user_scale_factor=self.config.user_scale_factor,
                corner_arm_tiles_x=self.config.corner_arm_tiles_x,
                corner_arm_tiles_y=self.config.corner_arm_tiles_y,
                show_corners=self.config.show_corners,
                fill_corner_blanks=self.config.fill_corner_blanks,
                unified_inner_outer_scale=self.config.unified_inner_outer_scale,
                # 整数拼接等偏好参数
                integer_join=getattr(self.config, "integer_join", False),
                border_overlap_px=getattr(self.config, "border_overlap_px", 0),
                corner_trim_alpha=getattr(self.config, "corner_trim_alpha", True),
                # Fixed-N模式参数
                tile_count_mode=getattr(self.config, "tile_count_mode", "auto"),
                outer_tiles_per_edge=getattr(self.config, "outer_tiles_per_edge", 10),
                inner_tiles_per_edge=getattr(self.config, "inner_tiles_per_edge", 10),
                border3_tiles_per_edge=getattr(self.config, "border3_tiles_per_edge", 10),
                border4_tiles_per_edge=getattr(self.config, "border4_tiles_per_edge", 10),
                preserve_thickness=getattr(self.config, "preserve_thickness", False)
            )

            # 有效性检查
            self._validate_layout_solution(self._layout_solution_cache)

            self.logger.debug("=== 布局求解完成 ===")

        return self._layout_solution_cache

    def _scale_layout_solution(self, layout_solution: LayoutSolution, scale_factor: float) -> LayoutSolution:
        """
        将 layout_solution 中的所有像素量级字段按 scale_factor 缩放（用于 DPI 覆盖时保持几何比例）。
        规则：
          - 自动缩放所有以 `_px` 结尾的整数属性；
          - 对 `*_corner_boxes`（坐标盒）、`*_corner_offsets_px`（偏移字典）做深度缩放；
          - 其它非像素字段（角度、计数、布尔等）保持不变。
        """
        scaled = copy.deepcopy(layout_solution)

        def _scale_int(val: int) -> int:
            return int(round(val * scale_factor))

        # 1) 普通 _px 整数字段
        for name, val in list(vars(scaled).items()):
            if name.endswith("_px") and isinstance(val, int):
                setattr(scaled, name, _scale_int(val))

        # 2) 角框坐标字典
        def _scale_boxes(boxes: Optional[dict]) -> Optional[dict]:
            if not boxes:
                return boxes
            out = {}
            for k, v in boxes.items():
                if v and len(v) == 4:
                    x1, y1, x2, y2 = v
                    out[k] = (_scale_int(x1), _scale_int(y1), _scale_int(x2), _scale_int(y2))
                else:
                    out[k] = v
            return out

        for field in ("outer_corner_boxes", "inner_corner_boxes", "border3_corner_boxes", "border4_corner_boxes"):
            if hasattr(scaled, field):
                setattr(scaled, field, _scale_boxes(getattr(scaled, field)))

        # 3) 角区 dx/dy 偏移（嵌套 dict）
        def _scale_offsets(offsets: Optional[dict]) -> Optional[dict]:
            if not offsets or not isinstance(offsets, dict):
                return offsets
            out = {}
            for edge, sub in offsets.items():
                if isinstance(sub, dict):
                    out[edge] = {k: _scale_int(v) if isinstance(v, int) else v for k, v in sub.items()}
                else:
                    out[edge] = sub
            return out

        for field in ("outer_corner_offsets_px", "inner_corner_offsets_px", "border3_corner_offsets_px", "border4_corner_offsets_px"):
            if hasattr(scaled, field):
                setattr(scaled, field, _scale_offsets(getattr(scaled, field)))

        return scaled

    def _rebuild_downstream_boxes(self, layout):
        """
        基于各层 '实际绘制厚度'（已由 BorderRenderer 回写），
        重新计算 inner/border3/border4 的基准矩形与角框坐标。
        只用最小必要信息，避免引入新的不一致。
        """
        canvas_px = getattr(layout, "canvas_px")
        bleed_px = getattr(layout, "bleed_px")

        # 累积厚度（统一用 *_border_width_px；如果某层不存在则按0处理）
        outer_w = int(getattr(layout, "outer_border_width_px", 0) or 0)
        inner_w = int(getattr(layout, "inner_border_width_px", 0) or 0)
        b3_w = int(getattr(layout, "border3_width_px", 0) or 0)
        b4_w = int(getattr(layout, "border4_width_px", 0) or 0)

        def layer_rect(offset):
            L = bleed_px + offset
            T = bleed_px + offset
            R = canvas_px - bleed_px - offset
            B = canvas_px - bleed_px - offset
            return L, T, R, B

        # outer 的角框不需要重建（用的就是 bleed 基准）
        # inner / border3 / border4 依次重建
        # ---- inner ----
        if hasattr(layout, "inner_S_per_corner_px"):
            L, T, R, B = layer_rect(outer_w)
            Smap = getattr(layout, "inner_S_per_corner_px", {}) or {}
            layout.inner_corner_boxes = {
                "TL": (L, T, L + Smap.get("TL", 0), T + Smap.get("TL", 0)),
                "TR": (R - Smap.get("TR", 0), T, R, T + Smap.get("TR", 0)),
                "BR": (R - Smap.get("BR", 0), B - Smap.get("BR", 0), R, B),
                "BL": (L, B - Smap.get("BL", 0), L + Smap.get("BL", 0), B),
            }

        # ---- border3 ----
        if hasattr(layout, "border3_S_per_corner_px"):
            L, T, R, B = layer_rect(outer_w + inner_w)
            Smap = getattr(layout, "border3_S_per_corner_px", {}) or {}
            layout.border3_corner_boxes = {
                "TL": (L, T, L + Smap.get("TL", 0), T + Smap.get("TL", 0)),
                "TR": (R - Smap.get("TR", 0), T, R, T + Smap.get("TR", 0)),
                "BR": (R - Smap.get("BR", 0), B - Smap.get("BR", 0), R, B),
                "BL": (L, B - Smap.get("BL", 0), L + Smap.get("BL", 0), B),
            }

        # ---- border4 ----
        if hasattr(layout, "border4_S_per_corner_px"):
            L, T, R, B = layer_rect(outer_w + inner_w + b3_w)
            Smap = getattr(layout, "border4_S_per_corner_px", {}) or {}
            layout.border4_corner_boxes = {
                "TL": (L, T, L + Smap.get("TL", 0), T + Smap.get("TL", 0)),
                "TR": (R - Smap.get("TR", 0), T, R, T + Smap.get("TR", 0)),
                "BR": (R - Smap.get("BR", 0), B - Smap.get("BR", 0), R, B),
                "BL": (L, B - Smap.get("BL", 0), L + Smap.get("BL", 0), B),
            }

        # 审计日志
        self.logger.info("[FixN/Sync] 重新构建下游角框完成："
                         f"outer_w={outer_w}, inner_w={inner_w}, b3_w={b3_w}, b4_w={b4_w}")

    def _sync_corners_by_formula(self, layer_key: str) -> None:
        """
        用“设计态比例 m = S_solver / B_solver”与最新的 B 实际值做同步，
        确保角花尺度与条带步长相位一致。
        """
        L = self.layout[layer_key]
        log = self.logger

        # 1) 取求解阶段的 S 与 B（这两个一定要来自同一阶段，保持配套）
        S_map = (L.get("S_per_corner_px") or
                {c: L.get("corner_side_px") for c in ("TL", "TR", "BR", "BL")})
        S_ref = int(round(sum(S_map.values()) / max(1, len(S_map))))  # 求个代表值

        B_solver_map = L.get("B_per_edge_px")  # 求解阶段的按边 B
        if B_solver_map and isinstance(B_solver_map, dict) and B_solver_map:
            B_ref = min(B_solver_map.values())
            B_ref_src = "B_per_edge_px"
        else:
            # 兜底：用条带单元的预缩放宽度 b0（但这不是最佳基准）
            b0 = (L.get("unit_step_w_scaled_px")
                or (L.get("unit_box") or {}).get("width_scaled")
                or L.get("unit_w_scaled_px")
                or L.get("unit_step_w_px"))
            if not b0:
                log.warning(f"[SyncByFormula] {layer_key}: 缺少 B 基准，放弃同步")
                return
            B_ref = float(b0)
            B_ref_src = "b0(width_scaled)"

        # 2) 计算设计态比例 m_design（用 S_solver / B_solver）
        m_design = float(S_ref) / float(B_ref)

        # 3) 选择用于同步的 B（优先用条带回写的实际 B）
        B_actual_map = L.get("B_actual_per_edge_px")
        if B_actual_map and isinstance(B_actual_map, dict) and B_actual_map:
            B_use = min(B_actual_map.values())
            B_use_src = "B_actual_per_edge_px"
        else:
            # 没有实际 B，就退回用求解期 B；再不行才用 b0
            B_use = B_ref
            B_use_src = B_ref_src

        # 4) 得到新的角花边长 S，并回写
        S_new = int(round(m_design * float(B_use)))
        L["corner_side_px"] = S_new
        # 同步按角的 S（保持统一）
        L["S_per_corner_px"] = {c: S_new for c in ("TL", "TR", "BR", "BL")}

        # 5) 日志
        log.info(
            f"[SyncByFormula] {layer_key}: m={m_design:.4f} "
            f"(ref={B_ref:.2f} from {B_ref_src}) "
            f"× B_use={B_use:.2f}({B_use_src}) -> S={S_new}"
        )

        # 6) 角区盒子依赖厚度/边长，重建一次（保持你原来的调用习惯）
        self._rebuild_downstream_boxes()
    # ---------- 生成图像 ----------

    def generate_template(self, output_path: Optional[str] = None, dpi_override: Optional[int] = None) -> Image.Image:
        """
        生成最终模板图（RGBA 画布）。如提供 output_path，则会输出 RGB 合成文件并写入正确的 DPI。
        支持 DPI 覆盖：几何比例完全保持，像素按目标 DPI 等比缩放。
        """
        layout_solution = self.solve_layout()
        outer_unit = self._analyze_outer_unit()
        inner_unit = self._analyze_inner_unit() or outer_unit

        effective_dpi = dpi_override or self.config.dpi
        scale_factor = effective_dpi / self.config.dpi if dpi_override else 1.0
        canvas_size_px = self._target_canvas_px(effective_dpi)

        # 固定校验：110cm @ 300dpi 必须是 12992
        if self.config.canvas_size_cm == 110 and effective_dpi == 300:
            assert canvas_size_px == 12992, f"目标像素应为 12992，当前={canvas_size_px}"

        # 彩色调试日志
        logger_manager = get_logger_manager()
        logger_manager.log_color_debug("template_canvas_creation", {
            "canvas_size": canvas_size_px,
            "background_rgb": self.config.background_color,
            "rgba_tuple": self.config.background_color + (255,),
            "original_dpi": self.config.dpi,
            "effective_dpi": effective_dpi,
            "scale_factor": scale_factor,
            "step": "基础画布创建"
        })

        # 创建 RGBA 画布
        canvas = Image.new("RGBA", (canvas_size_px, canvas_size_px), self.config.background_color + (255,))

        bleed_px = self.cm_to_px(self.config.bleed_width_cm, effective_dpi)
        inner_border_width_px = self.cm_to_px(self.config.inner_border_width_cm, effective_dpi)

        # DPI 覆盖：缩放 layout 像素字段
        scaled_layout = self._scale_layout_solution(layout_solution, scale_factor) if dpi_override else layout_solution

        # ★ 新增：按边独立几何重算（Fixed-N模式下确保每条边的B与每个角的S匹配）
        if self.config.tile_count_mode == "fixed_n":
            # --- outer ---
            n_outer = getattr(self.config, "outer_tiles_per_edge", 10)
            step_outer = getattr(scaled_layout, "outer_step_px", 0)            # 求解器给的步长(基准)
            S_outer = getattr(scaled_layout, "outer_corner_side_px", 0)        # 求解器给的统一S（用于估算m）
            m_outer = (S_outer / float(step_outer)) if step_outer else 0.5
            self.layout_solver._edgewise_corner_geometry(scaled_layout, "outer", n_outer, m_outer)

            # --- inner ---
            n_inner = getattr(self.config, "inner_tiles_per_edge", 10)
            step_inner = getattr(scaled_layout, "inner_step_px", 0)
            S_inner = getattr(scaled_layout, "inner_corner_side_px", 0)
            m_inner = (S_inner / float(step_inner)) if step_inner else 0.5
            self.layout_solver._edgewise_corner_geometry(scaled_layout, "inner", n_inner, m_inner)

            # 打点日志方便核对
            self.logger.info(f"[按边独立] outer B_per_edge={getattr(scaled_layout,'outer_B_per_edge_px',{})}")
            self.logger.info(f"[按边独立] outer S_per_corner={getattr(scaled_layout,'outer_S_per_corner_px',{})}")
            self.logger.info(f"[按边独立] inner B_per_edge={getattr(scaled_layout,'inner_B_per_edge_px',{})}")
            self.logger.info(f"[按边独立] inner S_per_corner={getattr(scaled_layout,'inner_S_per_corner_px',{})}")

        # 1) 外边框（根据tile_count_mode选择渲染方式）
        if self.config.border_pattern_path:
            pattern_img = Image.open(self.config.border_pattern_path).convert("RGBA")
            
            if self.config.tile_count_mode == "fixed_n":
                # 🔧 方案B：Fixed-N模式使用步长B做切向缩放，确保上下游一致
                B = getattr(scaled_layout, "outer_step_px", None)  # Fixed-N解里有步长
                if B and outer_unit.width > 0:
                    s_tan = B / float(outer_unit.width)  # s = B / b0
                    self.logger.info(f"[方案B] 外边框使用步长B={B}做切向缩放: s_tan={s_tan:.4f}")
                else:
                    # 兜底使用原来的缩放
                    s_tan = getattr(scaled_layout, "outer_scale_s", scaled_layout.scale_factor)
                    self.logger.warning(f"[方案B] 外边框兜底使用原缩放: s_tan={s_tan:.4f}")
                
                # Fixed-N模式：统一使用等比缩放（方案B已确保s_tan正确）
                unit_rgba = self.border_renderer.create_scaled_unit(
                    pattern_img, outer_unit, s_tan
                )
                canvas = self.border_renderer.render_edges_fixed_count(
                    canvas, unit_rgba, scaled_layout, which="outer",
                    n=self.config.outer_tiles_per_edge,
                    preserve_thickness=self.config.preserve_thickness
                )
                # 条带铺好后，用实际 B(L/n) 校准角花 S
                self._sync_corners_by_formula(scaled_layout, "outer")
                
                # 外边框条带渲染完成后 —— 同步几何给内层/角花
                self._rebuild_downstream_boxes(scaled_layout)
            else:
                # 传统模式：专家方案（误差扩散、整块对齐、避让角区）
                s = getattr(scaled_layout, "outer_scale_s", scaled_layout.scale_factor)
                unit_rgba = self.border_renderer.create_scaled_unit(pattern_img, outer_unit, s)
                canvas = self.border_renderer.render_edges_with_avoidance(
                    canvas=canvas,
                    unit_rgba=unit_rgba,
                    layout=scaled_layout,
                    which="outer"
                )

        # 2) 内边框（根据tile_count_mode选择渲染方式）
        if self.config.inner_border_pattern_path:
            pattern_img = Image.open(self.config.inner_border_pattern_path).convert("RGBA")
            
            if self.config.tile_count_mode == "fixed_n":
                # 🔧 方案B：Fixed-N模式使用步长B做切向缩放，确保上下游一致
                B = getattr(scaled_layout, "inner_step_px", None)  # Fixed-N解里有步长
                if B and inner_unit.width > 0:
                    s_tan = B / float(inner_unit.width)  # s = B / b0
                    self.logger.info(f"[方案B] 内边框使用步长B={B}做切向缩放: s_tan={s_tan:.4f}")
                else:
                    # 兜底使用内边框自己的缩放，不要用外边框的
                    s_tan = getattr(scaled_layout, "inner_scale_s", scaled_layout.scale_factor)
                    self.logger.warning(f"[方案B] 内边框兜底使用自己的缩放: s_tan={s_tan:.4f} (不使用outer_scale_s)")
                
                # Fixed-N模式：统一使用等比缩放（方案B已确保s_tan正确）
                unit_rgba = self.border_renderer.create_scaled_unit(
                    pattern_img, inner_unit, s_tan
                )
                canvas = self.border_renderer.render_edges_fixed_count(
                    canvas, unit_rgba, scaled_layout, which="inner",
                    n=self.config.inner_tiles_per_edge,
                    preserve_thickness=self.config.preserve_thickness
                )
                # 条带铺好后，用实际 B(L/n) 校准角花 S
                self._sync_corners_by_formula(scaled_layout, "inner")
                
                # 内边框条带渲染完成后 —— 同步几何给第三层/角花
                self._rebuild_downstream_boxes(scaled_layout)
            else:
                # 传统模式：专家方案
                s_inner = getattr(scaled_layout, "inner_scale_s", scaled_layout.scale_factor)
                unit_rgba = self.border_renderer.create_scaled_unit(pattern_img, inner_unit, s_inner)
                canvas = self.border_renderer.render_edges_with_avoidance(
                    canvas=canvas,
                    unit_rgba=unit_rgba,
                    layout=scaled_layout,
                    which="inner"
                )

        # 3) 第三层边框（根据tile_count_mode选择渲染方式）
        if self.config.border3_pattern_path:
            border3_unit = self._analyze_border3_unit() or inner_unit or outer_unit
            pattern_img = Image.open(self.config.border3_pattern_path).convert("RGBA")
            
            if self.config.tile_count_mode == "fixed_n":
                # 🔧 方案B：Fixed-N模式使用步长B做切向缩放，确保上下游一致
                B = getattr(scaled_layout, "border3_step_px", None)  # Fixed-N解里有步长
                if B and border3_unit.width > 0:
                    s_tan = B / float(border3_unit.width)  # s = B / b0
                    self.logger.info(f"[方案B] 第三层边框使用步长B={B}做切向缩放: s_tan={s_tan:.4f}")
                else:
                    # 兜底使用第三层自己的缩放，不要用其他层的
                    s_tan = getattr(scaled_layout, "border3_scale_s", scaled_layout.scale_factor)
                    self.logger.warning(f"[方案B] 第三层边框兜底使用自己的缩放: s_tan={s_tan:.4f} (不使用其他层的scale_s)")
                
                # Fixed-N模式：统一使用等比缩放（方案B已确保s_tan正确）
                unit_rgba = self.border_renderer.create_scaled_unit(
                    pattern_img, border3_unit, s_tan
                )
                canvas = self.border_renderer.render_edges_fixed_count(
                    canvas, unit_rgba, scaled_layout, which="border3",
                    n=self.config.border3_tiles_per_edge,
                    preserve_thickness=self.config.preserve_thickness
                )
                # 条带铺好后，用实际 B(L/n) 校准角花 S
                self._sync_corners_by_formula(scaled_layout, "border3")
                
                # 第三层条带渲染完成后 —— 同步几何给第四层/角花
                self._rebuild_downstream_boxes(scaled_layout)
            else:
                # 传统模式：专家方案
                s_border3 = getattr(scaled_layout, "border3_scale_s", scaled_layout.scale_factor)
                unit_rgba = self.border_renderer.create_scaled_unit(pattern_img, border3_unit, s_border3)
                canvas = self.border_renderer.render_edges_with_avoidance(
                    canvas=canvas,
                    unit_rgba=unit_rgba,
                    layout=scaled_layout,
                    which="border3"
                )
        else:
            border3_unit = None  # 供 border4 兜底

        # 4) 第四层边框（根据tile_count_mode选择渲染方式）
        if self.config.border4_pattern_path:
            border4_unit = self._analyze_border4_unit() or border3_unit or inner_unit or outer_unit
            pattern_img = Image.open(self.config.border4_pattern_path).convert("RGBA")
            
            if self.config.tile_count_mode == "fixed_n":
                # 🔧 方案B：Fixed-N模式使用步长B做切向缩放，确保上下游一致
                B = getattr(scaled_layout, "border4_step_px", None)  # Fixed-N解里有步长
                if B and border4_unit.width > 0:
                    s_tan = B / float(border4_unit.width)  # s = B / b0
                    self.logger.info(f"[方案B] 第四层边框使用步长B={B}做切向缩放: s_tan={s_tan:.4f}")
                else:
                    # 兜底使用第四层自己的缩放，不要用其他层的
                    s_tan = getattr(scaled_layout, "border4_scale_s", scaled_layout.scale_factor)
                    self.logger.warning(f"[方案B] 第四层边框兜底使用自己的缩放: s_tan={s_tan:.4f} (不使用其他层的scale_s)")
                
                # Fixed-N模式：统一使用等比缩放（方案B已确保s_tan正确）
                unit_rgba = self.border_renderer.create_scaled_unit(
                    pattern_img, border4_unit, s_tan
                )
                canvas = self.border_renderer.render_edges_fixed_count(
                    canvas, unit_rgba, scaled_layout, which="border4",
                    n=self.config.border4_tiles_per_edge,
                    preserve_thickness=self.config.preserve_thickness
                )
                # 条带铺好后，用实际 B(L/n) 校准角花 S
                self._sync_corners_by_formula(scaled_layout, "border4")
                
                # 第四层条带渲染完成后 —— 最终同步几何
                self._rebuild_downstream_boxes(scaled_layout)
            else:
                # 传统模式：专家方案
                s_border4 = getattr(scaled_layout, "border4_scale_s", scaled_layout.scale_factor)
                unit_rgba = self.border_renderer.create_scaled_unit(pattern_img, border4_unit, s_border4)
                canvas = self.border_renderer.render_edges_with_avoidance(
                    canvas=canvas,
                    unit_rgba=unit_rgba,
                    layout=scaled_layout,
                    which="border4"
                )

        # 5) 角区留白（图层分离模式：不填充，只清理角落重叠区域）
        canvas = self.border_renderer.render_corner_blanks(
            canvas=canvas,
            canvas_size_px=canvas_size_px,
            bleed_px=bleed_px,
            outer_border_width_px=scaled_layout.outer_border_width_px,
            inner_border_width_px=inner_border_width_px,
            outer_corner_eff_px=scaled_layout.outer_corner_side_px,
            inner_corner_eff_px=scaled_layout.inner_corner_side_px,
            border3_corner_eff_px=getattr(scaled_layout, "border3_corner_side_px", 0),
            border4_corner_eff_px=getattr(scaled_layout, "border4_corner_side_px", 0),
            border3_width_px=getattr(scaled_layout, "border3_width_px", 0),
            border4_width_px=getattr(scaled_layout, "border4_width_px", 0),
            bg_color=self.config.background_color,
            fill_corners=False
        )

        # 5.5) 外角花
        if self.config.outer_corner_asset_path and os.path.exists(self.config.outer_corner_asset_path):
            try:
                corner_rgba = Image.open(self.config.outer_corner_asset_path).convert("RGBA")
                if getattr(self.config, 'corner_trim_alpha', True):
                    bbox = corner_rgba.getbbox()
                    if bbox and (bbox != (0, 0, corner_rgba.width, corner_rgba.height)):
                        self.logger.debug(f"外角花裁剪透明边: bbox={bbox}")
                        corner_rgba = corner_rgba.crop(bbox)
                
                self.logger.info("[Corner] 即将渲染外角花（unified）")
                canvas = self.corner_renderer.render_corners_unified(canvas, corner_rgba, scaled_layout, "outer")
                self.logger.info("[Corner] 外角花渲染完成")
            except Exception as e:
                self.logger.error(f"外角花渲染失败: {e}")

        # 5.6) 内角花
        if self.config.inner_corner_asset_path and os.path.exists(self.config.inner_corner_asset_path):
            try:
                inner_corner_rgba = Image.open(self.config.inner_corner_asset_path).convert("RGBA")
                if getattr(self.config, 'corner_trim_alpha', True):
                    bbox = inner_corner_rgba.getbbox()
                    if bbox and (bbox != (0, 0, inner_corner_rgba.width, inner_corner_rgba.height)):
                        self.logger.debug(f"内角花裁剪透明边: bbox={bbox}")
                        inner_corner_rgba = inner_corner_rgba.crop(bbox)
                
                self.logger.info("[Corner] 即将渲染内角花（unified）")
                canvas = self.corner_renderer.render_corners_unified(canvas, inner_corner_rgba, scaled_layout, "inner")
                self.logger.info("[Corner] 内角花渲染完成")
            except Exception as e:
                self.logger.warning(f"内角花渲染失败: {e}")

        # 5.7) 第三层角花
        if self.config.border3_corner_asset_path and os.path.exists(self.config.border3_corner_asset_path):
            try:
                c3 = Image.open(self.config.border3_corner_asset_path).convert("RGBA")
                if getattr(self.config, 'corner_trim_alpha', True):
                    bbox = c3.getbbox()
                    if bbox and (bbox != (0, 0, c3.width, c3.height)):
                        self.logger.debug(f"第三层角花裁剪透明边: bbox={bbox}")
                        c3 = c3.crop(bbox)
                if getattr(scaled_layout, 'border3_corner_side_px', 0) > 0 and getattr(scaled_layout, 'border3_corner_boxes', None):
                    canvas = self.corner_renderer.render_corners_unified(canvas, c3, scaled_layout, "border3")
            except Exception as e:
                self.logger.warning(f"第三层角花渲染失败: {e}")

        # 5.8) 第四层角花
        if self.config.border4_corner_asset_path and os.path.exists(self.config.border4_corner_asset_path):
            try:
                c4 = Image.open(self.config.border4_corner_asset_path).convert("RGBA")
                if getattr(self.config, 'corner_trim_alpha', True):
                    bbox = c4.getbbox()
                    if bbox and (bbox != (0, 0, c4.width, c4.height)):
                        self.logger.debug(f"第四层角花裁剪透明边: bbox={bbox}")
                        c4 = c4.crop(bbox)
                if getattr(scaled_layout, 'border4_corner_side_px', 0) > 0 and getattr(scaled_layout, 'border4_corner_boxes', None):
                    canvas = self.corner_renderer.render_corners_unified(canvas, c4, scaled_layout, "border4")
            except Exception as e:
                self.logger.warning(f"第四层角花渲染失败: {e}")

        # 6) 中心区域
        center_region = self._calculate_center_region(
            scaled_layout, bleed_px, inner_border_width_px, canvas_size_px
        )
        if self.config.background_pattern_path:
            canvas = self._render_center_background(canvas, center_region)

        # 7) 中心小元素
        if self.config.grid_elements and self.config.grid_elements.enabled:
            canvas = self._render_grid_elements(canvas, center_region, scaled_layout)

        # 输出文件（可选）：从 RGBA 合成到 RGB 背景色，并写入 DPI
        if output_path:
            rgb_canvas = Image.new("RGB", canvas.size, self.config.background_color)
            if canvas.mode == "RGBA":
                rgb_canvas.paste(canvas, mask=canvas.split()[-1])
            else:
                rgb_canvas.paste(canvas)
            rgb_canvas.save(output_path, dpi=(effective_dpi, effective_dpi))

            # 输出一些可读信息
            self._print_generation_info(layout_solution, effective_dpi)

        return canvas

    # ---------- 校验 ----------

    def _validate_canvas_size(self):
        """验证画布尺寸是否大致可满足配置边框与角花（宽松校验，给出警告不强制中断）。"""
        canvas_px = self.cm_to_px(self.config.canvas_size_cm)
        bleed_px = self.cm_to_px(self.config.bleed_width_cm)

        fixed_border_width_px = (
            bleed_px +
            self.cm_to_px(self.config.inner_border_width_cm) +
            self.cm_to_px(self.config.border3_width_cm) +
            self.cm_to_px(self.config.border4_width_cm)
        )

        outer_corner_px = self.cm_to_px(self.config.outer_corner_blank_cm)
        inner_corner_px = self.cm_to_px(self.config.inner_corner_blank_cm)
        max_corner_px = max(outer_corner_px, inner_corner_px)

        estimated_outer_border_px = max_corner_px // 2

        min_required_px = 2 * (fixed_border_width_px + estimated_outer_border_px + max_corner_px) + self.cm_to_px(self.config.min_center_cm)
        min_required_cm = self.layout_solver.px_to_cm(min_required_px)

        self.logger.info("=" * 60)
        self.logger.info("画布尺寸预检")
        self.logger.info(f"  当前画布: {self.config.canvas_size_cm}cm ({canvas_px}px)")
        self.logger.info(f"  粗略最低需求: {min_required_cm:.1f}cm ({min_required_px}px)")
        if canvas_px < min_required_px * 0.8:  # 允许 20% 余量
            self.logger.warning(
                f"可能偏小：当前 {self.config.canvas_size_cm}cm，建议 ≥ {min_required_cm:.1f}cm；"
                f"若出现布局失败/中心过小，可增大 canvas_size_cm 或减小边框厚度。"
            )
        else:
            self.logger.info("通过")
        self.logger.info("=" * 60)

    def _validate_layout_solution(self, solution: LayoutSolution):
        """验证布局求解的有效性（中心区域、角花参数等）。"""
        self.logger.info("=" * 60)
        self.logger.info("布局结果校验")

        if solution.center_size_px <= 0:
            msg = (
                f"中心区域像素为非正值 ({solution.center_size_px}px)。"
                f"通常表示边框+角区占用超过画布，请增大画布或减小边框。"
            )
            self.logger.error(msg)
            self.logger.info("=" * 60)
            raise ValueError(msg)

        center_cm = self.layout_solver.px_to_cm(solution.center_size_px)
        self.logger.info(f"  中心区域: {center_cm:.1f}cm ({solution.center_size_px}px)")
        self.logger.info(f"  最小要求: {self.config.min_center_cm}cm")

        if center_cm < self.config.min_center_cm:
            warning_msg = f"中心区域偏小：{center_cm:.1f}cm < {self.config.min_center_cm}cm，可能影响视觉效果。"
            self.logger.warning(warning_msg)
            if not hasattr(solution, 'warnings') or solution.warnings is None:
                solution.warnings = []
            solution.warnings.append(warning_msg)

        if hasattr(solution, 'outer_corner_side_px') and solution.outer_corner_side_px > 0:
            self.logger.info(f"  外角边长: {self.layout_solver.px_to_cm(solution.outer_corner_side_px):.1f}cm")
        if hasattr(solution, 'inner_corner_side_px') and solution.inner_corner_side_px > 0:
            self.logger.info(f"  内角边长: {self.layout_solver.px_to_cm(solution.inner_corner_side_px):.1f}cm")

        self.logger.info("通过")
        self.logger.info("=" * 60)

    # ---------- 中心区域与子元素 ----------

    def _calculate_center_region(
        self, layout_solution: LayoutSolution, bleed_px: int,
        inner_border_width_px: int, canvas_size_px: int
    ) -> Tuple[int, int, int, int]:
        """
        计算中心区域外接矩形（避开出血区 + 外/内/3/4 边框厚度）并做基本有效性校验。
        """
        margin = (
            bleed_px +
            layout_solution.outer_border_width_px +
            inner_border_width_px +
            getattr(layout_solution, "border3_width_px", 0) +
            getattr(layout_solution, "border4_width_px", 0)
        )
        center_size = canvas_size_px - 2 * margin
        if center_size <= 0:
            msg = (
                f"中心区域像素为 {center_size}px（非正）。"
                f"margin={margin}px, canvas={canvas_size_px}px。"
            )
            self.logger.error(msg)
            raise ValueError(msg)
        return (margin, margin, canvas_size_px - margin, canvas_size_px - margin)

    def _render_center_background(
        self, canvas: Image.Image, center_region: Tuple[int, int, int, int]
    ) -> Image.Image:
        """在中心区域平铺背景图案。"""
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
            self.logger.warning(f"中心背景渲染失败: {e}")
        return canvas

    def _render_grid_elements(
        self, canvas: Image.Image, center_region: Tuple[int, int, int, int], layout_solution: LayoutSolution
    ) -> Image.Image:
        """渲染中心小元素。"""
        try:
            scaling_factor = self.center_manager.calculate_center_scaling_factor(layout_solution.center_size_px)
            positions = self.center_manager.generate_grid_layout(center_region, self.config.grid_elements, scaling_factor)
            canvas = self.center_manager.render_grid_elements(canvas, positions, self.config.grid_elements, scaling_factor)
        except Exception as e:
            self.logger.warning(f"小元素渲染失败: {e}")
        return canvas

    def _print_generation_info(self, layout_solution: LayoutSolution, effective_dpi: Optional[int] = None):
        effective_dpi = effective_dpi or self.config.dpi
        self.logger.info("=" * 50)
        self.logger.info("布局摘要：")
        self.logger.info(f"  缩放系数: {layout_solution.scale_factor:.3f}")
        self.logger.info(f"  重复数量: {layout_solution.repeat_count_length}")
        self.logger.info(f"  行数: {layout_solution.row_count}")
        self.logger.info(f"  外边框厚度: {self.layout_solver.px_to_cm(layout_solution.outer_border_width_px):.1f}cm")
        self.logger.info(f"  中心区域: {self.layout_solver.px_to_cm(layout_solution.center_size_px):.1f}cm")
        self.logger.info(f"  质量分: {layout_solution.quality_score:.3f}")
        self.logger.info(f"  输出 DPI: {effective_dpi}")
        if getattr(layout_solution, "warnings", None):
            self.logger.warning("  警告：")
            for w in layout_solution.warnings:
                self.logger.warning(f"   - {w}")
        self.logger.info("=" * 50)

    # ---------- 配置与信息 ----------

    def get_template_info(self) -> Dict:
        """为 UI/调试提供的结构化信息。"""
        try:
            outer_unit = self._analyze_outer_unit()
            layout_solution = self.solve_layout()

            info = {
                "config": {
                    "canvas_size_cm": self.config.canvas_size_cm,
                    "desired_rows": self.config.desired_rows,
                    "scale_range": self.config.scale_range,
                    "inner_border_mode": self.config.inner_border_mode,
                },
                "pattern_analysis": self.pattern_analyzer.get_pattern_info(self.config.border_pattern_path),
                "layout_solution": {
                    "scale_factor": layout_solution.scale_factor,
                    "repeat_count": layout_solution.repeat_count_length,
                    "row_count": layout_solution.row_count,
                    "outer_border_width_cm": self.layout_solver.px_to_cm(layout_solution.outer_border_width_px),
                    "center_size_cm": self.layout_solver.px_to_cm(layout_solution.center_size_px),
                    "quality_score": layout_solution.quality_score,
                    "warnings": getattr(layout_solution, "warnings", []),
                },
                "center_layout": {},
            }

            if self.config.grid_elements:
                info["center_layout"] = self.center_manager.generate_center_layout_info(
                    layout_solution.center_size_px, self.config.grid_elements
                )

            if self.config.inner_border_pattern_path:
                inner_unit = self._analyze_inner_unit()
                info["inner_pattern_analysis"] = {
                    "unit_box": {
                        "width": inner_unit.width,
                        "height": inner_unit.height,
                        "x_offset": inner_unit.x_offset,
                        "image_width": inner_unit.image_width,
                        "image_height": inner_unit.image_height,
                    }
                }

            return info
        except Exception as e:
            return {"error": str(e)}

    # ---------- PSD 导出 ----------

    def export_psd(self, output_path: str, dpi_override: Optional[int] = None, method: str = "psd_tools") -> str:
        """
        导出 PSD 文件（多图层结构；完整 DPI 元数据）。
        method: "psd_tools"（已实现） | "pytoshop"/"gimp"（英文版未完全实现）
        """
        try:
            from .psd_exporter import (
                create_psd_with_psd_tools,
                create_psd_with_pytoshop,
                create_psd_with_gimp_script
            )
        except ImportError:
            from psd_exporter import (
                create_psd_with_psd_tools,
                create_psd_with_pytoshop,
                create_psd_with_gimp_script
            )

        print(f"\n[START] Exporting PSD file - Method: {method}")
        print(f"[OUTPUT] Path: {output_path}")
        if dpi_override:
            print(f"[DPI] Override: {dpi_override} (Default: {self.config.dpi})")

        if method == "psd_tools":
            result_path, message = create_psd_with_psd_tools(self, output_path, dpi_override, generate_png=False)
        elif method == "pytoshop":
            result_path, message = create_psd_with_pytoshop(self, output_path, dpi_override)
        elif method == "gimp":
            result_path, message = create_psd_with_gimp_script(self, output_path, dpi_override)
        else:
            raise ValueError(f"Unsupported PSD creation method: {method}. Supported: psd_tools, pytoshop, gimp")

        print(f"\n[RESULT] Export result:")
        print(message)

        if result_path:
            return result_path
        else:
            raise RuntimeError(f"PSD export failed: {message}")

    def export_psd_all_methods(self, base_output_path: str, dpi_override: Optional[int] = None) -> dict:
        """
        依次测试所有可用导出方法（便于对比与回归）
        """
        methods = ["psd_tools", "pytoshop", "gimp"]
        results = {}

        print(f"\n[START] Testing all PSD export methods")
        print(f"[BASE PATH] {base_output_path}")

        for method in methods:
            output_path = f"{base_output_path}_{method}.psd"
            print(f"\n{'='*50}")
            print(f"[TEST] Method: {method.upper()}")
            print(f"{'='*50}")

            try:
                result_path = self.export_psd(output_path, dpi_override, method)
                results[method] = (True, result_path)
                print(f"[SUCCESS] {method} method completed")

            except Exception as e:
                results[method] = (False, str(e))
                print(f"[FAILED] {method} method failed: {str(e)}")

        print(f"\n{'='*60}")
        print("[SUMMARY] PSD export method test results")
        print(f"{'='*60}")

        for method, (success, result) in results.items():
            status = "[SUCCESS]" if success else "[FAILED]"
            print(f"{method.upper():>12}: {status}")
            if success:
                size_mb = os.path.getsize(result) / (1024 * 1024) if os.path.exists(result) else 0
                print(f"             File: {result} ({size_mb:.2f} MB)")
            else:
                print(f"             Error: {result}")

        successful_methods = [m for m, (s, _) in results.items() if s]
        print(f"\n[SUMMARY] Successful methods: {len(successful_methods)}/{len(methods)}")
        if successful_methods:
            print(f"   Recommended: {successful_methods[0]} (preferred)")

        return results

    # ---------- 配置文件 I/O ----------

    @classmethod
    def from_config_file(cls, config_path: str) -> "AdaptiveHeadscarfTemplate":
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        cfg = AdaptiveTemplateConfig()
        cfg.canvas_size_cm = data.get("canvas_size_cm", cfg.canvas_size_cm)
        cfg.desired_rows = data.get("desired_rows", cfg.desired_rows)
        if "scale_range" in data:
            cfg.scale_range = tuple(data["scale_range"])

        base = os.path.dirname(config_path)
        if "border_pattern_path" in data:
            cfg.border_pattern_path = os.path.join(base, data["border_pattern_path"])
        if "inner_border_pattern_path" in data:
            cfg.inner_border_pattern_path = os.path.join(base, data["inner_border_pattern_path"])
        if "border3_pattern_path" in data:
            cfg.border3_pattern_path = os.path.join(base, data["border3_pattern_path"])
        if "border4_pattern_path" in data:
            cfg.border4_pattern_path = os.path.join(base, data["border4_pattern_path"])
        if "background_pattern_path" in data:
            cfg.background_pattern_path = os.path.join(base, data["background_pattern_path"])

        # 第三/四层参数
        cfg.border3_width_cm = data.get("border3_width_cm", cfg.border3_width_cm)
        cfg.border3_tile_mode = data.get("border3_tile_mode", cfg.border3_tile_mode)
        cfg.border4_width_cm = data.get("border4_width_cm", cfg.border4_width_cm)
        cfg.border4_tile_mode = data.get("border4_tile_mode", cfg.border4_tile_mode)

        # 行数
        cfg.outer_border_rows = data.get("outer_border_rows", cfg.outer_border_rows)
        cfg.inner_border_rows = data.get("inner_border_rows", cfg.inner_border_rows)
        cfg.border3_rows = data.get("border3_rows", cfg.border3_rows)
        cfg.border4_rows = data.get("border4_rows", cfg.border4_rows)

        # 角花路径 & 角臂提示
        cfg.outer_corner_asset_path = data.get("outer_corner_asset_path", cfg.outer_corner_asset_path)
        cfg.inner_corner_asset_path = data.get("inner_corner_asset_path", cfg.inner_corner_asset_path)
        cfg.border3_corner_asset_path = data.get("border3_corner_asset_path", cfg.border3_corner_asset_path)
        cfg.border4_corner_asset_path = data.get("border4_corner_asset_path", cfg.border4_corner_asset_path)
        cfg.outer_corner_units_hint = data.get("outer_corner_units_hint", cfg.outer_corner_units_hint)
        cfg.inner_corner_units_hint = data.get("inner_corner_units_hint", cfg.inner_corner_units_hint)
        cfg.border3_corner_units_hint = data.get("border3_corner_units_hint", cfg.border3_corner_units_hint)
        cfg.border4_corner_units_hint = data.get("border4_corner_units_hint", cfg.border4_corner_units_hint)

        # 中心小元素
        if "grid_elements" in data:
            g = data["grid_elements"]
            cfg.grid_elements = GridElementConfig(
                element_type=g.get("element_type", "square"),
                element_pattern=g.get("element_pattern"),
                size_cm=g.get("size_cm", 3.0),
                spacing_cm=g.get("spacing_cm", 12.25),
                top_margin_cm=g.get("top_margin_cm", 6.125),
                row2_offset_cm=g.get("row2_offset_cm", 6.125),
                color=tuple(g.get("color", [0, 0, 0])),
                enabled=g.get("enabled", True),
                anchor_mode=g.get("anchor_mode", "relative"),
            )

        if "background_color" in data:
            cfg.background_color = tuple(data["background_color"])

        return cls(cfg)

    def save_config(self, config_path: str):
        data = {
            "canvas_size_cm": self.config.canvas_size_cm,
            "bleed_width_cm": self.config.bleed_width_cm,
            "dpi": self.config.dpi,
            "desired_rows": self.config.desired_rows,
            "scale_range": list(self.config.scale_range),
            "outer_corner_blank_cm": self.config.outer_corner_blank_cm,
            "inner_corner_blank_cm": self.config.inner_corner_blank_cm,
            "inner_border_mode": self.config.inner_border_mode,
            "inner_border_width_cm": self.config.inner_border_width_cm,
            "min_center_cm": self.config.min_center_cm,
            "background_color": list(self.config.background_color),
            # 行数
            "outer_border_rows": self.config.outer_border_rows,
            "inner_border_rows": self.config.inner_border_rows,
            "border3_rows": self.config.border3_rows,
            "border4_rows": self.config.border4_rows,
            # 角花
            "outer_corner_asset_path": self.config.outer_corner_asset_path,
            "inner_corner_asset_path": self.config.inner_corner_asset_path,
            "border3_corner_asset_path": self.config.border3_corner_asset_path,
            "border4_corner_asset_path": self.config.border4_corner_asset_path,
            "outer_corner_units_hint": self.config.outer_corner_units_hint,
            "inner_corner_units_hint": self.config.inner_corner_units_hint,
            "border3_corner_units_hint": self.config.border3_corner_units_hint,
            "border4_corner_units_hint": self.config.border4_corner_units_hint,
        }

        # 第三/四层
        data["border3_width_cm"] = self.config.border3_width_cm
        data["border3_tile_mode"] = self.config.border3_tile_mode
        data["border4_width_cm"] = self.config.border4_width_cm
        data["border4_tile_mode"] = self.config.border4_tile_mode

        # 固定条数模式
        data["tile_count_mode"] = self.config.tile_count_mode
        data["outer_tiles_per_edge"] = self.config.outer_tiles_per_edge
        data["inner_tiles_per_edge"] = self.config.inner_tiles_per_edge
        data["border3_tiles_per_edge"] = self.config.border3_tiles_per_edge
        data["border4_tiles_per_edge"] = self.config.border4_tiles_per_edge
        data["preserve_thickness"] = self.config.preserve_thickness

        base = os.path.dirname(config_path)
        if self.config.border_pattern_path:
            data["border_pattern_path"] = os.path.relpath(self.config.border_pattern_path, base)
        if self.config.inner_border_pattern_path:
            data["inner_border_pattern_path"] = os.path.relpath(self.config.inner_border_pattern_path, base)
        if self.config.border3_pattern_path:
            data["border3_pattern_path"] = os.path.relpath(self.config.border3_pattern_path, base)
        if self.config.border4_pattern_path:
            data["border4_pattern_path"] = os.path.relpath(self.config.border4_pattern_path, base)
        if self.config.background_pattern_path:
            data["background_pattern_path"] = os.path.relpath(self.config.background_pattern_path, base)

        if self.config.grid_elements:
            ge = self.config.grid_elements
            data["grid_elements"] = {
                "element_type": ge.element_type,
                "element_pattern": ge.element_pattern,
                "size_cm": ge.size_cm,
                "spacing_cm": ge.spacing_cm,
                "top_margin_cm": ge.top_margin_cm,
                "row2_offset_cm": ge.row2_offset_cm,
                "color": list(ge.color),
                "enabled": ge.enabled,
                "anchor_mode": ge.anchor_mode,
            }

        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    # ---------- 回归/测试工具（可选） ----------

    def _ensure_layout_consistency(self, layout: LayoutSolution, path_name: str):
        """
        打印关键参数用于一致性检查（不同输出路径共享同一 LayoutSolution）。
        """
        key_params = {
            'path': path_name,
            's': getattr(layout, 'outer_scale_s', 0),
            'uh_s': getattr(layout, 'outer_unit_h_scaled_px', getattr(layout, 'outer_step_px', 0)),
            'uw_s': getattr(layout, 'outer_unit_w_scaled_px', 0),
            'step': getattr(layout, 'outer_step_px', 0),
            'S': getattr(layout, 'outer_corner_side_px', 0),
            'boxes_TL': layout.outer_corner_boxes.get('TL', None) if getattr(layout, 'outer_corner_boxes', None) else None,
            'boxes_TR': layout.outer_corner_boxes.get('TR', None) if getattr(layout, 'outer_corner_boxes', None) else None,
            'boxes_BR': layout.outer_corner_boxes.get('BR', None) if getattr(layout, 'outer_corner_boxes', None) else None,
            'boxes_BL': layout.outer_corner_boxes.get('BL', None) if getattr(layout, 'outer_corner_boxes', None) else None,
        }
        self.logger.info(f"[{path_name}] 关键参数: {key_params}")
        assert key_params['s'] > 0, f"{path_name}: 缩放因子必须 > 0"
        assert key_params['S'] > 0, f"{path_name}: 角花边长 S 必须 > 0"
        return key_params

    def _mathematical_constraint_check(self, layout: LayoutSolution):
        """一些简单的数学约束检查（用于回归对齐）。"""
        checks = []
        # span >= 0
        span_top = (getattr(layout, 'canvas_px', 0) - 2 * getattr(layout, 'bleed_px', 0)) - 2 * getattr(layout, 'outer_corner_side_px', 0)
        checks.append(("top_span >= 0", span_top >= 0))
        expected_size = self.cm_to_px(110, 300)
        checks.append(("110cm@300dpi==12992", expected_size == 12992))
        for name, ok in checks:
            self.logger.info(("✔" if ok else "✘") + f" {name}")
            assert ok, f"约束检查失败: {name}"
        self.logger.info("✔ 数学约束检查通过")

    def _pixel_level_seam_check(self, test_output_path: str = "seam_check_test.png"):
        """像素级接缝检查（需手动 400% 放大观测）。"""
        img = self.generate_template()
        img.save(test_output_path, dpi=(300, 300))
        layout = self.solve_layout()
        L = getattr(layout, 'bleed_px', 0)
        S = getattr(layout, 'outer_corner_side_px', 0)
        self.logger.info(f"接缝检查输出: {test_output_path}")
        self.logger.info(f"  TL角区: ({L},{L}) - ({L+S},{L+S}) 等区域观察是否有 1px 缝/重合")
        return test_output_path

    def run_complete_regression_test(self):
        """简单的回归流程：一致性→约束→输出→接缝。"""
        self.logger.info("\n" + "=" * 60)
        self.logger.info("开始回归测试")
        self.logger.info("=" * 60)
        try:
            layout = self.solve_layout()
            preview_params = self._ensure_layout_consistency(layout, "预览")
            self._mathematical_constraint_check(layout)

            test_png = self.generate_template(output_path="regression_test.png")
            assert test_png.size == (12992, 12992), f"输出尺寸错误: {test_png.size}"

            seam_test_path = self._pixel_level_seam_check("seam_regression_test.png")

            self.logger.info("\n✔ 回归测试通过")
            self.logger.info(f"关键参数: {preview_params}")
            self.logger.info(f"接缝检查文件: {seam_test_path}")
            return True
        except Exception as e:
            self.logger.error(f"\n✘ 回归测试失败: {e}")
            return False
