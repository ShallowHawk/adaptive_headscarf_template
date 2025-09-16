"""
AdaptiveLayoutSolver - 自适应布局求解器
根据输入参数和约束条件，自动计算最优的边框厚度、缩放因子和布局参数
"""

import math
import os
from typing import Tuple, Dict, Optional, List
from dataclasses import dataclass
from PIL import Image  # 新增：用于读取角花素材尺寸
try:
    from .pattern_analyzer import UnitBox
except ImportError:
    from pattern_analyzer import UnitBox

@dataclass
class LayoutSolution:
    """布局解决方案"""
    # 核心参数
    scale_factor: float        # s - 等比缩放因子
    repeat_count_length: int   # N - 长度方向整数重复数
    row_count: int            # M - 厚度方向行数
    outer_border_width_px: int # Wout_px - 外边框厚度(像素)
    center_size_px: int       # C_px - 中心区域边长(像素)
    
    # 角空白参数
    outer_corner_effective_px: int  # Cout_eff - 外角空白有效尺寸
    inner_corner_effective_px: int  # Cin_eff - 内角空白有效尺寸
    border3_corner_effective_px: int  # C3_eff - 第三层边框角空白有效尺寸
    border4_corner_effective_px: int  # C4_eff - 第四层边框角空白有效尺寸
    
    # 有效边长
    outer_border_effective_length_px: int  # L_out_eff - 外边框有效边长
    inner_border_effective_length_px: int  # L_in_eff - 内边框有效边长
    border3_effective_length_px: int  # L_3_eff - 第三层边框有效边长
    border4_effective_length_px: int  # L_4_eff - 第四层边框有效边长
    
    # 新增：第三层和第四层边框宽度
    border3_width_px: int  # W3_px - 第三层边框宽度(像素)
    border4_width_px: int  # W4_px - 第四层边框宽度(像素)
    
    # 相位参数
    phase_offsets: Dict[str, float]    # 四边相位偏移
    mirror_parities: Dict[str, int]    # 四边镜像奇偶
    
    # 质量评估
    quality_score: float      # 解决方案质量分数
    warnings: List[str]       # 警告信息
    
    # 新增：边框行数配置
    outer_border_rows: int = 1
    inner_border_rows: int = 1  
    border3_rows: int = 1
    border4_rows: int = 1
    
    # === 新增角花功能统一数据模型 ===
    # 统一缩放权威(Scale Authority)
    scale_authority: str = "border"  # "border" | "corner"
    
    # 外边框角花参数
    outer_unit_w_px: int = 0      # 外边框单位宽度(原始)
    outer_unit_h_px: int = 0      # 外边框单位高度(原始) 
    outer_unit_w_scaled_px: int = 0  # 缩放后单位宽度
    outer_unit_h_scaled_px: int = 0  # 缩放后单位高度
    outer_step_px: int = 0           # 外边框步长(=outer_unit_w_scaled_px)
    outer_corner_side_px: int = 0    # 外角区边长(像素)
    outer_corner_boxes: Dict[str, Tuple[int,int,int,int]] = None  # TL/TR/BR/BL角框
    
    # 内边框角花参数  
    inner_unit_w_px: int = 0      # 内边框单位宽度(原始)
    inner_unit_h_px: int = 0      # 内边框单位高度(原始)
    inner_unit_w_scaled_px: int = 0  # 缩放后单位宽度
    inner_unit_h_scaled_px: int = 0  # 缩放后单位高度 
    inner_step_px: int = 0           # 内边框步长
    inner_corner_side_px: int = 0    # 内角区边长(像素)
    inner_corner_boxes: Dict[str, Tuple[int,int,int,int]] = None  # 内角框
    
    # 方向映射
    edge_rotation: Dict[str, int] = None     # top=0, right=270, bottom=180, left=90
    corner_rotation: Dict[str, int] = None   # TL=0, TR=270, BR=180, BL=90
    
    # 🔧 新增：统一缩放因子字段（专家方案）
    outer_scale_s: float = 0.0     # 唯一缩放因子s（边框权威模式）
    inner_scale_s: float = 0.0     # 内边框缩放因子（通常等于outer_scale_s）
    
    # —— 第三层边框（border3）——
    border3_scale_s: float = 0.0
    border3_unit_w_px: int = 0
    border3_unit_h_px: int = 0
    border3_unit_w_scaled_px: int = 0
    border3_unit_h_scaled_px: int = 0
    border3_step_px: int = 0
    border3_corner_side_px: int = 0
    border3_corner_boxes: Dict[str, Tuple[int,int,int,int]] = None
    border3_corner_offsets_px: Dict[str, Dict[str, int]] = None
    border3_edge_metrics: Dict[str, Dict[str, int]] = None
    
    # —— 第四层边框（border4）——
    border4_scale_s: float = 0.0
    border4_unit_w_px: int = 0
    border4_unit_h_px: int = 0
    border4_unit_w_scaled_px: int = 0
    border4_unit_h_scaled_px: int = 0
    border4_step_px: int = 0
    border4_corner_side_px: int = 0
    border4_corner_boxes: Dict[str, Tuple[int,int,int,int]] = None
    border4_corner_offsets_px: Dict[str, Dict[str, int]] = None
    border4_edge_metrics: Dict[str, Dict[str, int]] = None
    
    # 🔧 专家方案新增字段：边框避让距离
    outer_corner_offsets_px: Dict[str, Dict[str, int]] = None  # 边框避让距离 {"top": {"left": dx, "right": dx}, ...}
    inner_corner_offsets_px: Dict[str, Dict[str, int]] = None  # 内边框避让距离
    
    # 🔧 误差扩散方案新增字段：边缘度量
    outer_edge_metrics: Dict[str, Dict[str, int]] = None  # 外边框边缘度量 {"top": {"length": xxx, "count": xxx}, ...}
    inner_edge_metrics: Dict[str, Dict[str, int]] = None  # 内边框边缘度量
    
    # 🔧 新增：按边/按角独立字段（解决条带与角花节拍不一致问题）
    outer_B_per_edge_px: Dict[str, float] = None      # 每条边独立的步长B {'top': B_top, 'right': B_right, ...}
    inner_B_per_edge_px: Dict[str, float] = None      # 内边框每条边独立的步长B
    border3_B_per_edge_px: Dict[str, float] = None    # 第三层边框每条边独立的步长B
    border4_B_per_edge_px: Dict[str, float] = None    # 第四层边框每条边独立的步长B
    
    outer_S_per_corner_px: Dict[str, int] = None      # 每个角独立的尺寸S {'TL': S_TL, 'TR': S_TR, ...}
    inner_S_per_corner_px: Dict[str, int] = None      # 内边框每个角独立的尺寸S
    border3_S_per_corner_px: Dict[str, int] = None    # 第三层边框每个角独立的尺寸S
    border4_S_per_corner_px: Dict[str, int] = None    # 第四层边框每个角独立的尺寸S
    
    # 常量
    dpi: int = 300
    canvas_px: int = 12992
    bleed_px: int = 236
    
    # 新增字段（放在最后避免dataclass参数顺序问题）
    inner_border_width_px: int = 0  # 内边框厚度(像素)

class AdaptiveLayoutSolver:
    """自适应布局求解器"""
    
    def __init__(self):
        # 初始化日志系统
        try:
            from .logger_manager import get_module_logger
        except ImportError:
            from logger_manager import get_module_logger
        self.logger = get_module_logger('layout_solver')
        
        # 默认参数
        self.canvas_size_cm = 110
        self.bleed_width_cm = 2
        self.dpi = 300
        self.outer_corner_blank_cm = 15
        self.inner_corner_blank_cm = 6
        self.inner_border_width_cm = 6  # 可配置为固定或跟随策略
        self.border3_width_cm = 6.0     # 第三层边框宽度
        self.border4_width_cm = 6.0     # 第四层边框宽度
        self.min_center_cm = 50
        self.scale_range = (0.8, 1.25)
        
    def cm_to_px(self, cm: float) -> int:
        """厘米转像素"""
        return int(round(cm * self.dpi / 2.54))
    
    def px_to_cm(self, px: int) -> float:
        """像素转厘米"""
        return px * 2.54 / self.dpi
    
    def _corner_side_from_asset(self, s_layer: float, uh_s: int, asset_path: Optional[str], units_hint: int = 1) -> int:
        """
        计算角花贴片边长S：
        - 优先使用角花素材像素尺寸：S = round(min(w,h) * s_layer)
        - 素材缺省时，回退：S = uh_s * max(1, units_hint)
        """
        try:
            if asset_path:
                img = Image.open(asset_path)
                w, h = img.size
                return int(round(min(w, h) * s_layer))
        except Exception:
            pass
        return int(round(uh_s * max(1, units_hint)))
    
    def solve_adaptive_layout(self, 
                            unit_box: UnitBox,  # outer
                            *,
                            inner_unit_box: Optional[UnitBox] = None,
                            border3_unit_box: Optional[UnitBox] = None,
                            border4_unit_box: Optional[UnitBox] = None,
                            desired_rows: int = 1,
                            scale_range: Optional[Tuple[float, float]] = None,
                            inner_border_mode: str = "fixed_cm",
                            manual_scale_factor: Optional[float] = None,
                            outer_border_rows: int = 1,
                            inner_border_rows: int = 1,
                            border3_rows: int = 1,
                            border4_rows: int = 1,
                            # 新增角花参数
                            scale_authority: str = "border",
                            outer_corner_asset_path: Optional[str] = None,
                            inner_corner_asset_path: Optional[str] = None,
                            outer_corner_units_hint: int = 1,
                            inner_corner_units_hint: int = 1,
                            border3_corner_units_hint: int = 1,
                            border4_corner_units_hint: int = 1,
                            snap_to_unit: bool = True,
                            rotation_strategy: str = "rotate",
                            # 🔧 专家方案新增参数
                            unit_size_source: str = "whole_image",
                            manual_unit_w_raw: Optional[int] = None,
                            manual_unit_h_raw: Optional[int] = None,
                            user_scale_factor: float = 1.0,
                            corner_arm_tiles_x: int = 1,
                            corner_arm_tiles_y: int = 1,
                            show_corners: bool = True,
                            fill_corner_blanks: bool = False,
                            unified_inner_outer_scale: bool = False,
                            # 新增：整数拼接与容错参数
                            integer_join: bool = False,
                            border_overlap_px: int = 0,
                            corner_trim_alpha: bool = True,
                            # 新增：Fixed-N模式参数
                            tile_count_mode: str = "auto",
                            outer_tiles_per_edge: int = 10,
                            inner_tiles_per_edge: int = 10,
                            border3_tiles_per_edge: int = 10,
                            border4_tiles_per_edge: int = 10,
                            preserve_thickness: bool = True) -> LayoutSolution:
        """
        求解自适应布局
        
        Args:
            unit_box: 节奏单元框
            desired_rows: 期望行数M
            scale_range: 缩放范围
            inner_border_mode: 内边框模式 ("fixed_cm" | "follow_ratio")
            manual_scale_factor: 手动指定的缩放因子（优先级最高）
            outer_border_rows: 外边框行数，默认1
            inner_border_rows: 内边框行数，默认1
            border3_rows: 第三层边框行数，默认1
            border4_rows: 第四层边框行数，默认1
            integer_join: 是否使用整数拼接模式
            border_overlap_px: 边框重叠像素数
            corner_trim_alpha: 是否修剪角花透明区域
            
        Returns:
            LayoutSolution: 布局解决方案
        """
        if scale_range is None:
            scale_range = self.scale_range
        
        if tile_count_mode == "fixed_n":
            # Fixed-N模式：使用闭式解
            solution = self._solve_fixed_n_mode(
                unit_box, 
                inner_unit_box=inner_unit_box,
                border3_unit_box=border3_unit_box,
                border4_unit_box=border4_unit_box,
                outer_tiles_per_edge=outer_tiles_per_edge, 
                inner_tiles_per_edge=inner_tiles_per_edge, 
                border3_tiles_per_edge=border3_tiles_per_edge, 
                border4_tiles_per_edge=border4_tiles_per_edge,
                outer_corner_units_hint=outer_corner_units_hint, 
                inner_corner_units_hint=inner_corner_units_hint,
                border3_corner_units_hint=border3_corner_units_hint, 
                border4_corner_units_hint=border4_corner_units_hint,
                outer_border_rows=outer_border_rows, 
                inner_border_rows=inner_border_rows, 
                border3_rows=border3_rows, 
                border4_rows=border4_rows,
                preserve_thickness=preserve_thickness
            )
        elif manual_scale_factor is not None:
            # 手动模式：直接使用指定的缩放因子
            solution = self._solve_with_fixed_scale(
                unit_box, desired_rows, manual_scale_factor, inner_border_mode,
                outer_border_rows, inner_border_rows, border3_rows, border4_rows
            )
        elif scale_authority == "corner":
            # 角花权威模式
            solution = self.solve_with_corner_authority(
                unit_box, outer_corner_asset_path, inner_corner_asset_path,
                outer_corner_units_hint, inner_corner_units_hint, snap_to_unit, rotation_strategy,
                desired_rows=desired_rows, inner_border_mode=inner_border_mode,
                outer_border_rows=outer_border_rows, inner_border_rows=inner_border_rows,
                border3_rows=border3_rows, border4_rows=border4_rows
            )
        else:
            # 边框权威模式（原有逻辑）
            solution = self._solve_border_authority(unit_box, desired_rows, scale_range, inner_border_mode, 
                                                  outer_border_rows, inner_border_rows, border3_rows, border4_rows)
        
        # 设置角花相关字段
        solution.scale_authority = scale_authority
        # 注意：单元尺寸由各个求解模式自己设置，这里不再覆盖
        
        # 计算角花几何参数 - 传递专家方案参数
        solution = self.calculate_corner_geometry(
            solution, scale_authority, outer_corner_units_hint, inner_corner_units_hint,
            border3_corner_units_hint, border4_corner_units_hint, snap_to_unit,
            # 专家方案新增参数
            unit_size_source, manual_unit_w_raw, manual_unit_h_raw,
            user_scale_factor, corner_arm_tiles_x, corner_arm_tiles_y,
            outer_corner_asset_path, inner_corner_asset_path,
            # 新增border3/4的asset_path参数
            getattr(self, "border3_corner_asset_path", None),
            getattr(self, "border4_corner_asset_path", None),
            unified_inner_outer_scale,
            # Fixed-N模式参数
            tile_count_mode
        )
        
        return solution
    
    def _solve_border_authority(self, unit_box: UnitBox, desired_rows: int, scale_range: Tuple[float, float],
                               inner_border_mode: str, outer_border_rows: int, inner_border_rows: int,
                               border3_rows: int, border4_rows: int) -> LayoutSolution:
        """边框权威模式求解（原有逻辑）"""
        # 基础像素尺寸
        canvas_size_px = self.cm_to_px(self.canvas_size_cm)
        bleed_px = self.cm_to_px(self.bleed_width_cm)
        outer_corner_target_px = self.cm_to_px(self.outer_corner_blank_cm)
        inner_corner_target_px = self.cm_to_px(self.inner_corner_blank_cm)
        
        # 尝试不同的配置，找到最优解
        best_solution = None
        best_score = -1
        
        # 首先尝试期望行数，然后在必要时降级
        for current_rows in range(desired_rows, 0, -1):
            for scale_attempts in range(50):  # 尝试不同的缩放因子
                # 在指定范围内搜索缩放因子
                scale_factor = scale_range[0] + (scale_range[1] - scale_range[0]) * scale_attempts / 49
                
                # 计算外边框厚度
                outer_border_width_px = math.ceil(unit_box.height * scale_factor * current_rows)
                
                # 新的自适应角空白计算：基于几何约束确保各区域不重叠
                outer_corner_eff = self._calculate_adaptive_outer_corner(
                    canvas_size_px, bleed_px, outer_border_width_px, 
                    outer_corner_target_px, unit_box.width * scale_factor
                )
                
                # 计算外边框有效边长
                outer_eff_length = (canvas_size_px - 2 * bleed_px) - 2 * outer_corner_eff
                
                if outer_eff_length <= 0:
                    continue
                
                # 计算最佳重复数N
                target_unit_width = unit_box.width * scale_factor
                if target_unit_width <= 0:
                    continue
                    
                repeat_count = round(outer_eff_length / target_unit_width)
                if repeat_count <= 0:
                    continue
                
                # 反算实际的缩放因子
                actual_scale = outer_eff_length / (repeat_count * unit_box.width)
                
                # 检查缩放因子是否在允许范围内
                if not (scale_range[0] <= actual_scale <= scale_range[1]):
                    continue
                
                # 重新计算边框厚度（基于实际缩放因子）
                outer_border_width_px = math.ceil(unit_box.height * actual_scale * current_rows)
                
                # 重新计算外角空白（基于实际缩放因子）
                outer_corner_eff = self._calculate_adaptive_outer_corner(
                    canvas_size_px, bleed_px, outer_border_width_px, 
                    outer_corner_target_px, unit_box.width * actual_scale
                )
                
                # 计算内边框参数
                if inner_border_mode == "fixed_cm":
                    inner_border_width_px = self.cm_to_px(self.inner_border_width_cm)
                else:  # follow_ratio
                    inner_border_width_px = outer_border_width_px // 3  # 示例比例
                
                # 内角空白自适应计算：基于几何约束和外角空白
                inner_corner_eff = self._calculate_adaptive_inner_corner(
                    canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px,
                    outer_corner_eff, inner_corner_target_px, unit_box.width * actual_scale
                )
                
                # 计算第三层和第四层边框宽度
                border3_width_px = self.cm_to_px(getattr(self, 'border3_width_cm', 6.0))
                border4_width_px = self.cm_to_px(getattr(self, 'border4_width_cm', 6.0))
                
                # 计算中心区域尺寸（需要减去所有边框宽度）
                center_size_px = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px + border4_width_px)
                
                # 检查中心区域是否足够大
                center_size_cm = self.px_to_cm(center_size_px)
                if center_size_cm < self.min_center_cm:
                    continue
                
                # 计算第三层和第四层边框的角空白
                border3_corner_eff = self._calculate_adaptive_border3_corner(
                    canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px, border3_width_px,
                    outer_corner_eff, inner_corner_eff, unit_box.width * actual_scale
                )
                
                border4_corner_eff = self._calculate_adaptive_border4_corner(
                    canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px, border3_width_px, border4_width_px,
                    outer_corner_eff, inner_corner_eff, border3_corner_eff, unit_box.width * actual_scale
                )
                
                # 计算各边框的有效边长
                inner_border_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px)
                inner_eff_length = inner_border_rect_side - 2 * inner_corner_eff
                
                border3_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px)
                border3_eff_length = border3_rect_side - 2 * border3_corner_eff
                
                border4_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px)
                border4_eff_length = border4_rect_side - 2 * border4_corner_eff
                
                # 计算相位参数
                phase_offsets, mirror_parities = self._calculate_phase_continuity(
                    outer_eff_length, unit_box.width * actual_scale
                )
                
                # 评估解决方案质量
                quality_score = self._evaluate_solution_quality(
                    actual_scale, scale_range, current_rows, desired_rows, 
                    center_size_cm, repeat_count
                )
                
                if quality_score > best_score:
                    best_score = quality_score
                    best_solution = LayoutSolution(
                        scale_factor=actual_scale,
                        repeat_count_length=repeat_count,
                        row_count=current_rows,
                        outer_border_width_px=outer_border_width_px,
                        inner_border_width_px=inner_border_width_px,  # 新增：内边框厚度
                        center_size_px=center_size_px,
                        outer_corner_effective_px=outer_corner_eff,
                        inner_corner_effective_px=inner_corner_eff,
                        border3_corner_effective_px=border3_corner_eff,
                        border4_corner_effective_px=border4_corner_eff,
                        outer_border_effective_length_px=outer_eff_length,
                        inner_border_effective_length_px=inner_eff_length,
                        border3_effective_length_px=border3_eff_length,
                        border4_effective_length_px=border4_eff_length,
                        border3_width_px=border3_width_px,
                        border4_width_px=border4_width_px,
                        phase_offsets=phase_offsets,
                        mirror_parities=mirror_parities,
                        quality_score=quality_score,
                        warnings=self._generate_warnings(actual_scale, scale_range, current_rows, desired_rows),
                        outer_border_rows=outer_border_rows,
                        inner_border_rows=inner_border_rows,
                        border3_rows=border3_rows,
                        border4_rows=border4_rows
                    )
        
        if best_solution is None:
            # 如果没有找到合适的解决方案，返回一个安全的默认解决方案
            return self._create_fallback_solution(unit_box, canvas_size_px, bleed_px)
        
        return best_solution
    
    def _solve_with_fixed_scale(self, 
                               unit_box: UnitBox,
                               desired_rows: int,
                               scale_factor: float,
                               inner_border_mode: str,
                               outer_border_rows: int = 1,
                               inner_border_rows: int = 1,
                               border3_rows: int = 1,
                               border4_rows: int = 1) -> LayoutSolution:
        """使用固定缩放因子求解布局"""
        
        # 基础像素尺寸
        canvas_size_px = self.cm_to_px(self.canvas_size_cm)
        bleed_px = self.cm_to_px(self.bleed_width_cm)
        outer_corner_target_px = self.cm_to_px(self.outer_corner_blank_cm)
        inner_corner_target_px = self.cm_to_px(self.inner_corner_blank_cm)
        
        # 计算外边框厚度
        outer_border_width_px = math.ceil(unit_box.height * scale_factor * desired_rows)
        
        # 计算角空白
        outer_corner_eff = self._calculate_adaptive_outer_corner(
            canvas_size_px, bleed_px, outer_border_width_px, 
            outer_corner_target_px, unit_box.width * scale_factor
        )
        
        # 计算外边框有效边长
        outer_eff_length = (canvas_size_px - 2 * bleed_px) - 2 * outer_corner_eff
        
        # 计算重复数量
        repeat_count = max(1, round(outer_eff_length / (unit_box.width * scale_factor)))
        
        # 计算内边框参数
        if inner_border_mode == "fixed_cm":
            inner_border_width_px = self.cm_to_px(self.inner_border_width_cm)
        else:
            inner_border_width_px = outer_border_width_px // 3
        
        inner_corner_eff = self._calculate_adaptive_inner_corner(
            canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px,
            outer_corner_eff, inner_corner_target_px, unit_box.width * scale_factor
        )
        
        # 计算第三层和第四层边框宽度
        border3_width_px = self.cm_to_px(getattr(self, 'border3_width_cm', 6.0))
        border4_width_px = self.cm_to_px(getattr(self, 'border4_width_cm', 6.0))
        
        # 计算新边框的角空白
        border3_corner_eff = self._calculate_adaptive_border3_corner(
            canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px, border3_width_px,
            outer_corner_eff, inner_corner_eff, unit_box.width * scale_factor
        )
        border4_corner_eff = self._calculate_adaptive_border4_corner(
            canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px, border3_width_px, border4_width_px,
            outer_corner_eff, inner_corner_eff, border3_corner_eff, unit_box.width * scale_factor
        )
        
        # 计算中心区域
        center_size_px = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px + border4_width_px)
        
        # 计算各边框有效边长
        inner_border_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px)
        inner_eff_length = inner_border_rect_side - 2 * inner_corner_eff
        
        border3_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px)
        border3_eff_length = border3_rect_side - 2 * border3_corner_eff
        
        border4_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px)
        border4_eff_length = border4_rect_side - 2 * border4_corner_eff
        
        # 相位参数
        phase_offsets, mirror_parities = self._calculate_phase_continuity(
            outer_eff_length, unit_box.width * scale_factor
        )
        
        return LayoutSolution(
            scale_factor=scale_factor,
            repeat_count_length=repeat_count,
            row_count=desired_rows,
            outer_border_width_px=outer_border_width_px,
            inner_border_width_px=inner_border_width_px,  # 新增：内边框厚度
            center_size_px=center_size_px,
            outer_corner_effective_px=outer_corner_eff,
            inner_corner_effective_px=inner_corner_eff,
            border3_corner_effective_px=border3_corner_eff,
            border4_corner_effective_px=border4_corner_eff,
            outer_border_effective_length_px=outer_eff_length,
            inner_border_effective_length_px=inner_eff_length,
            border3_effective_length_px=border3_eff_length,
            border4_effective_length_px=border4_eff_length,
            border3_width_px=border3_width_px,
            border4_width_px=border4_width_px,
            phase_offsets=phase_offsets,
            mirror_parities=mirror_parities,
            quality_score=1.0,  # 手动模式给满分
            warnings=["使用手动指定的缩放因子"],
            outer_border_rows=outer_border_rows,
            inner_border_rows=inner_border_rows,
            border3_rows=border3_rows,
            border4_rows=border4_rows
        )
    
    def _calculate_phase_continuity(self, effective_length: int, unit_width: float) -> Tuple[Dict[str, float], Dict[str, int]]:
        """
        计算四边相位连续性参数
        
        Args:
            effective_length: 有效边长
            unit_width: 缩放后的单元宽度
            
        Returns:
            Tuple[相位偏移, 镜像奇偶]
        """
        # 四边按顺序累计长度（假设四边有效长度相等）
        cumulative_lengths = {
            'top': 0,
            'right': effective_length,
            'bottom': 2 * effective_length,
            'left': 3 * effective_length
        }
        
        phase_offsets = {}
        mirror_parities = {}
        
        for side, cum_length in cumulative_lengths.items():
            # 相位偏移（在单元内的位置）
            phase_offsets[side] = cum_length % unit_width
            
            # 镜像奇偶（决定是否需要镜像）
            mirror_parities[side] = int(cum_length // unit_width) % 2
        
        return phase_offsets, mirror_parities
    
    def _evaluate_solution_quality(self, 
                                 scale_factor: float, 
                                 scale_range: Tuple[float, float],
                                 actual_rows: int,
                                 desired_rows: int,
                                 center_size_cm: float,
                                 repeat_count: int) -> float:
        """
        评估解决方案质量
        
        Args:
            scale_factor: 实际缩放因子
            scale_range: 允许的缩放范围
            actual_rows: 实际行数
            desired_rows: 期望行数
            center_size_cm: 中心区域尺寸(cm)
            repeat_count: 重复数量
            
        Returns:
            float: 质量分数 (0-1)
        """
        score = 0.0
        
        # 1. 缩放因子接近1.0的程度 (权重: 0.3)
        scale_score = 1.0 - abs(scale_factor - 1.0) / max(abs(scale_range[0] - 1.0), abs(scale_range[1] - 1.0))
        score += 0.3 * max(0, scale_score)
        
        # 2. 行数匹配程度 (权重: 0.25)
        row_score = 1.0 if actual_rows == desired_rows else 0.5
        score += 0.25 * row_score
        
        # 3. 中心区域大小合理性 (权重: 0.2)
        # 64cm是理想中心尺寸
        center_score = 1.0 - abs(center_size_cm - 64) / 20  # 在44-84cm范围内得分较高
        score += 0.2 * max(0, min(1, center_score))
        
        # 4. 重复数量合理性 (权重: 0.15)
        # 偏好3-8个重复单元
        if 3 <= repeat_count <= 8:
            repeat_score = 1.0
        elif 2 <= repeat_count <= 10:
            repeat_score = 0.8
        else:
            repeat_score = 0.5
        score += 0.15 * repeat_score
        
        # 5. 缩放因子在范围内的程度 (权重: 0.1)
        range_score = 1.0  # 已经保证在范围内
        score += 0.1 * range_score
        
        return min(1.0, score)
    
    def _generate_warnings(self, 
                         scale_factor: float, 
                         scale_range: Tuple[float, float],
                         actual_rows: int,
                         desired_rows: int) -> List[str]:
        """生成警告信息"""
        warnings = []
        
        if scale_factor < scale_range[0] + 0.05:
            warnings.append("缩放因子接近下限，素材可能过大")
        elif scale_factor > scale_range[1] - 0.05:
            warnings.append("缩放因子接近上限，素材可能过小")
        
        if actual_rows != desired_rows:
            warnings.append(f"实际行数({actual_rows})与期望行数({desired_rows})不符，已自动调整")
        
        if scale_factor < 0.3:
            warnings.append("素材被显著缩小，可能影响视觉效果")
        elif scale_factor > 3.0:
            warnings.append("素材被显著放大，可能影响清晰度")
        
        return warnings
    
    def _quantize_scale(self, E_px: int, unit_w_raw: int, Nx: int, Ny: int,
                       scale_range=(0.8, 1.25), prefer_s: float = None):
        """
        量化缩放：找到满足 E = (n + 2*Nx)*step 的 (s, step, n)
        同时要求：n_v = E/step - 2*Ny >= 1
        """
        self.logger.info(f"[量化] 输入参数: E_px={E_px}, unit_w_raw={unit_w_raw}, Nx={Nx}, Ny={Ny}")
        self.logger.info(f"[量化] scale_range={scale_range}, prefer_s={prefer_s}")
        
        candidates = []
        for n in range(3, 81):
            denom = n + 2 * Nx
            if E_px % denom != 0:
                continue
            step = E_px // denom
            s = step / float(unit_w_raw)
            if not (scale_range[0] <= s <= scale_range[1]):
                self.logger.debug(f"[量化] 跳过 n={n}, s={s:.4f} (超出范围)")
                continue
            n_v = (E_px // step) - 2 * Ny   # 与纵向臂长一致（对称方案）
            if n_v < 1:
                self.logger.debug(f"[量化] 跳过 n={n}, n_v={n_v} (纵向不合法)")
                continue
            # 简单评分：偏好 s≈1、n 在 5-15、靠近 prefer_s
            score = 0.4 * (1.0 - abs(s - 1.0))
            score += 0.3 if 5 <= n <= 15 else (0.2 if 3 <= n <= 20 else 0.0)
            if prefer_s is not None:
                score += 0.3 * (1.0 - abs(s - prefer_s) / max(abs(prefer_s), 0.1))
            candidates.append((score, s, step, n))
            self.logger.debug(f"[量化] 候选: n={n}, s={s:.4f}, step={step}, score={score:.3f}")

        self.logger.info(f"[量化] 找到 {len(candidates)} 个候选解")
        
        if not candidates:
            self.logger.error(f"[量化] 量化失败：在范围{scale_range}内未找到合法挡位")
            self.logger.error(f"[量化] 尝试的参数组合: E_px={E_px}, Nx={Nx}, Ny={Ny}")
            raise ValueError(f"量化失败：在范围{scale_range}内未找到合法挡位")

        candidates.sort(key=lambda x: x[0], reverse=True)
        _, best_s, best_step, best_n = candidates[0]
        
        # 验证结果
        actual_E = (best_n + 2 * Nx) * best_step
        n_v_check = (E_px // best_step) - 2 * Ny
        
        self.logger.info(f"[量化] ✓ 最佳结果: s={best_s:.4f}, step={best_step}, n={best_n}")
        self.logger.info(f"[量化] ✓ 验证: 期望E={E_px}, 计算E={actual_E}, 误差={abs(E_px-actual_E)}")
        self.logger.info(f"[量化] ✓ 纵向检查: n_v={n_v_check} (应≥1)")
        
        return best_s, best_step, best_n
    
    def _calculate_adaptive_outer_corner(self, 
                                       canvas_size_px: int,
                                       bleed_px: int, 
                                       outer_border_width_px: int,
                                       target_corner_px: int,
                                       scaled_unit_width: float) -> int:
        """
        计算自适应外角空白尺寸
        
        基于几何约束确保：
        1. 外边框有效长度至少能放下一个图案单元
        2. 不超过目标角空白值
        3. 与边框厚度成合理比例
        """
        # 计算可用的总边长（去掉出血区域）
        available_edge_length = canvas_size_px - 2 * bleed_px
        
        # 确保有效长度至少能容纳一个完整单元
        min_effective_length = max(scaled_unit_width, 100)  # 至少100px有效长度
        max_corner_from_length = (available_edge_length - min_effective_length) // 2
        
        # 基于边框厚度的合理角空白（避免过小或过大）
        thickness_based_corner = max(
            outer_border_width_px,  # 至少等于边框厚度
            int(outer_border_width_px * 1.2)  # 理想情况是厚度的1.2倍
        )
        
        # 综合约束，选择最小值确保安全
        adaptive_corner = min(
            thickness_based_corner,     # 基于厚度的合理值
            max_corner_from_length,     # 基于长度约束的上限
            target_corner_px,           # 不超过用户设定的目标值
            available_edge_length // 4  # 不超过可用边长的1/4
        )
        
        return max(adaptive_corner, outer_border_width_px // 2)  # 最小值保证
    
    def _calculate_adaptive_inner_corner(self,
                                       canvas_size_px: int,
                                       bleed_px: int,
                                       outer_border_width_px: int,
                                       inner_border_width_px: int,
                                       outer_corner_eff_px: int,
                                       target_inner_corner_px: int,
                                       scaled_unit_width: float) -> int:
        """
        计算自适应内角空白尺寸
        
        基于几何约束和外角空白确保：
        1. 内边框有效长度至少能放下一个图案单元
        2. 与外角空白协调，避免重叠
        3. 不超过目标内角空白值
        """
        # 计算内边框矩形的边长
        inner_border_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px)
        
        if inner_border_rect_side <= 0:
            return 0  # 内边框区域不存在
        
        # 确保内边框有效长度至少能容纳一个完整单元
        min_effective_length = max(scaled_unit_width, 80)  # 至少80px有效长度
        max_inner_corner_from_length = (inner_border_rect_side - min_effective_length) // 2
        
        # 基于内边框厚度的合理角空白
        thickness_based_inner_corner = max(
            inner_border_width_px // 2,   # 至少是内边框厚度的一半
            int(inner_border_width_px * 0.8)  # 理想情况是厚度的0.8倍
        )
        
        # 确保与外角空白不冲突的约束
        # 内角空白不应该太大，避免与外角空白在视觉上竞争
        max_inner_from_outer = min(outer_corner_eff_px, inner_border_width_px * 2)
        
        # 综合约束，选择最小值确保安全
        adaptive_inner_corner = min(
            thickness_based_inner_corner,    # 基于厚度的合理值
            max_inner_corner_from_length,    # 基于长度约束的上限
            target_inner_corner_px,          # 不超过用户设定的目标值
            max_inner_from_outer,            # 不与外角空白冲突
            inner_border_rect_side // 6      # 不超过内边框矩形边长的1/6
        )
        
        return max(adaptive_inner_corner, inner_border_width_px // 4)  # 最小值保证
    
    def _create_fallback_solution(self, unit_box: UnitBox, canvas_size_px: int, bleed_px: int) -> LayoutSolution:
        """创建安全的回退解决方案"""
        # 使用保守的参数
        scale_factor = 1.0
        repeat_count = 4
        row_count = 1
        
        # 计算基本的边框尺寸
        outer_border_width_px = self.cm_to_px(15)  # 固定15cm
        inner_border_width_px = self.cm_to_px(6)   # 固定6cm
        border3_width_px = self.cm_to_px(6)        # 固定6cm
        border4_width_px = self.cm_to_px(6)        # 固定6cm
        
        # 回退方案的自适应角空白计算
        outer_corner_eff = self._calculate_adaptive_outer_corner(
            canvas_size_px, bleed_px, outer_border_width_px, 
            self.cm_to_px(self.outer_corner_blank_cm), unit_box.width
        )
        inner_corner_eff = self._calculate_adaptive_inner_corner(
            canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px,
            outer_corner_eff, self.cm_to_px(self.inner_corner_blank_cm), unit_box.width
        )
        border3_corner_eff = self._calculate_adaptive_border3_corner(
            canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px, border3_width_px,
            outer_corner_eff, inner_corner_eff, unit_box.width
        )
        border4_corner_eff = self._calculate_adaptive_border4_corner(
            canvas_size_px, bleed_px, outer_border_width_px, inner_border_width_px, border3_width_px, border4_width_px,
            outer_corner_eff, inner_corner_eff, border3_corner_eff, unit_box.width
        )
        
        outer_eff_length = (canvas_size_px - 2 * bleed_px) - 2 * outer_corner_eff
        inner_border_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px)
        inner_eff_length = inner_border_rect_side - 2 * inner_corner_eff
        
        border3_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px)
        border3_eff_length = border3_rect_side - 2 * border3_corner_eff
        
        border4_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px)
        border4_eff_length = border4_rect_side - 2 * border4_corner_eff
        
        center_size_px = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px + border4_width_px)
        
        phase_offsets = {'top': 0, 'right': 0, 'bottom': 0, 'left': 0}
        mirror_parities = {'top': 0, 'right': 0, 'bottom': 0, 'left': 0}
        
        return LayoutSolution(
            scale_factor=scale_factor,
            repeat_count_length=repeat_count,
            row_count=row_count,
            outer_border_width_px=outer_border_width_px,
            inner_border_width_px=inner_border_width_px,  # 新增：内边框厚度
            center_size_px=center_size_px,
            outer_corner_effective_px=outer_corner_eff,
            inner_corner_effective_px=inner_corner_eff,
            border3_corner_effective_px=border3_corner_eff,
            border4_corner_effective_px=border4_corner_eff,
            outer_border_effective_length_px=outer_eff_length,
            inner_border_effective_length_px=inner_eff_length,
            border3_effective_length_px=border3_eff_length,
            border4_effective_length_px=border4_eff_length,
            border3_width_px=border3_width_px,
            border4_width_px=border4_width_px,
            phase_offsets=phase_offsets,
            mirror_parities=mirror_parities,
            quality_score=0.5,
            warnings=["使用回退解决方案，请检查输入参数"],
            outer_border_rows=1,
            inner_border_rows=1,
            border3_rows=1,
            border4_rows=1
        )
    
    def update_config(self, 
                     canvas_size_cm: Optional[float] = None,
                     bleed_width_cm: Optional[float] = None,
                     outer_corner_blank_cm: Optional[float] = None,
                     inner_corner_blank_cm: Optional[float] = None,
                     inner_border_width_cm: Optional[float] = None,
                     border3_width_cm: Optional[float] = None,
                     border4_width_cm: Optional[float] = None,
                     min_center_cm: Optional[float] = None,
                     scale_range: Optional[Tuple[float, float]] = None,
                     dpi: Optional[int] = None):
        """更新配置参数"""
        if canvas_size_cm is not None:
            self.canvas_size_cm = canvas_size_cm
        if bleed_width_cm is not None:
            self.bleed_width_cm = bleed_width_cm
        if outer_corner_blank_cm is not None:
            self.outer_corner_blank_cm = outer_corner_blank_cm
        if inner_corner_blank_cm is not None:
            self.inner_corner_blank_cm = inner_corner_blank_cm
        if inner_border_width_cm is not None:
            self.inner_border_width_cm = inner_border_width_cm
        if border3_width_cm is not None:
            self.border3_width_cm = border3_width_cm
        if border4_width_cm is not None:
            self.border4_width_cm = border4_width_cm
        if min_center_cm is not None:
            self.min_center_cm = min_center_cm
        if scale_range is not None:
            self.scale_range = scale_range
        if dpi is not None:
            self.dpi = dpi
    
    def _calculate_adaptive_border3_corner(self,
                                         canvas_size_px: int,
                                         bleed_px: int,
                                         outer_border_width_px: int,
                                         inner_border_width_px: int,
                                         border3_width_px: int,
                                         outer_corner_eff_px: int,
                                         inner_corner_eff_px: int,
                                         scaled_unit_width: float) -> int:
        """
        计算自适应第三层边框角空白尺寸
        
        基于几何约束确保：
        1. 第三层边框有效长度至少能放下一个图案单元
        2. 与外层边框角空白协调，避免重叠
        """
        # 计算第三层边框矩形的边长
        border3_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px)
        
        if border3_rect_side <= 0:
            return 0  # 第三层边框区域不存在
        
        # 基于内角空白计算第三层角空白，通常比内角空白稍小
        target_border3_corner = max(1, int(inner_corner_eff_px * 0.8))
        
        # 确保有效长度至少能放下一个单元
        min_eff_length = max(10, scaled_unit_width)  # 最小10像素或一个单元宽度
        max_corner_size = (border3_rect_side - min_eff_length) // 2
        
        return min(target_border3_corner, max_corner_size, border3_rect_side // 4)
    
    def _calculate_adaptive_border4_corner(self,
                                         canvas_size_px: int,
                                         bleed_px: int,
                                         outer_border_width_px: int,
                                         inner_border_width_px: int,
                                         border3_width_px: int,
                                         border4_width_px: int,
                                         outer_corner_eff_px: int,
                                         inner_corner_eff_px: int,
                                         border3_corner_eff_px: int,
                                         scaled_unit_width: float) -> int:
        """
        计算自适应第四层边框角空白尺寸
        
        基于几何约束确保：
        1. 第四层边框有效长度至少能放下一个图案单元
        2. 与其他边框角空白协调，避免重叠
        """
        # 计算第四层边框矩形的边长
        border4_rect_side = canvas_size_px - 2 * (bleed_px + outer_border_width_px + inner_border_width_px + border3_width_px)
        
        if border4_rect_side <= 0:
            return 0  # 第四层边框区域不存在
        
        # 基于第三层角空白计算第四层角空白，通常比第三层角空白稍小
        target_border4_corner = max(1, int(border3_corner_eff_px * 0.8))
        
        # 确保有效长度至少能放下一个单元
        min_eff_length = max(10, scaled_unit_width)  # 最小10像素或一个单元宽度
        max_corner_size = (border4_rect_side - min_eff_length) // 2
        
        return min(target_border4_corner, max_corner_size, border4_rect_side // 4)
    
    def solve_with_corner_authority(self, 
                                  unit_box: UnitBox,
                                  outer_corner_asset_path: Optional[str] = None,
                                  inner_corner_asset_path: Optional[str] = None,
                                  outer_corner_units_hint: int = 1,
                                  inner_corner_units_hint: int = 1,
                                  snap_to_unit: bool = True,
                                  rotation_strategy: str = "rotate",
                                  **kwargs) -> LayoutSolution:
        """
        以角花为权威的求解方法
        """
        from PIL import Image
        import os
        
        canvas_size_px = self.cm_to_px(self.canvas_size_cm)
        bleed_px = self.cm_to_px(self.bleed_width_cm)
        
        # 默认缩放因子（如果角花不可用）
        default_scale = 1.0
        
        # 处理外角花
        if outer_corner_asset_path and os.path.exists(outer_corner_asset_path):
            try:
                corner_img = Image.open(outer_corner_asset_path)
                corner_side_native = min(corner_img.size)
                
                # 计算角花单位数N
                N = max(1, outer_corner_units_hint or round(corner_side_native / unit_box.height))
                
                # 以角花为权威计算缩放因子
                scale_factor = corner_side_native / (N * unit_box.height)
                scale_factor = max(0.1, min(10.0, scale_factor))  # 限制范围
                
            except Exception:
                scale_factor = default_scale
        else:
            scale_factor = default_scale
            
        # 使用角花权威的缩放因子调用原有求解逻辑
        return self._solve_with_fixed_scale(
            unit_box, kwargs.get('desired_rows', 1), scale_factor, 
            kwargs.get('inner_border_mode', 'fixed_cm'),
            kwargs.get('outer_border_rows', 1),
            kwargs.get('inner_border_rows', 1), 
            kwargs.get('border3_rows', 1),
            kwargs.get('border4_rows', 1)
        )
    
    def calculate_corner_geometry(self, 
                                 layout_solution: LayoutSolution,
                                 scale_authority: str = "border",
                                 outer_corner_units_hint: int = 1,
                                 inner_corner_units_hint: int = 1,
                                 border3_corner_units_hint: int = 1,
                                 border4_corner_units_hint: int = 1,
                                 snap_to_unit: bool = True,
                                 # 专家方案新增参数
                                 unit_size_source: str = "whole_image",
                                 manual_unit_w_raw: Optional[int] = None,
                                 manual_unit_h_raw: Optional[int] = None,
                                 user_scale_factor: float = 1.0,
                                 corner_arm_tiles_x: int = 1,
                                 corner_arm_tiles_y: int = 1,
                                 outer_corner_asset_path: Optional[str] = None,
                                 inner_corner_asset_path: Optional[str] = None,
                                 border3_corner_asset_path: Optional[str] = None,
                                 border4_corner_asset_path: Optional[str] = None,
                                 unified_inner_outer_scale: bool = False,
                                 # Fixed-N模式参数
                                 tile_count_mode: str = "auto") -> LayoutSolution:
        """
        专家方案角花几何计算 - 完全重构版
        严格按照专家方案：唯一缩放因子 + 线性倍率 + 精确避让
        """
        from PIL import Image
        
        # 步骤0: 读取单元尺寸 - 按专家方案
        if unit_size_source == "manual":
            if manual_unit_w_raw is None:
                raise ValueError("manual模式必须指定manual_unit_w_raw")
            unit_w_raw = manual_unit_w_raw
            unit_h_raw = manual_unit_h_raw or layout_solution.outer_unit_h_px  # 使用现有高度作为默认值
        else:  # "whole_image"
            unit_w_raw = layout_solution.outer_unit_w_px  # 使用现有的单位尺寸
            unit_h_raw = layout_solution.outer_unit_h_px
        
        # 步骤1: 挡位量化缩放因子（专家方案核心）
        canvas_px = self.cm_to_px(self.canvas_size_cm)
        bleed_px = self.cm_to_px(self.bleed_width_cm)
        E_px = canvas_px - 2 * bleed_px

        # Fixed-N模式：跳过量化，直接使用已计算的值
        if tile_count_mode == "fixed_n":
            self.logger.info("Fixed-N模式：跳过量化，使用已计算的缩放参数")
            # 直接使用Fixed-N模式求解器已经计算好的值
            s = layout_solution.outer_scale_s
            step_quant = layout_solution.outer_step_px
            uh_s = layout_solution.outer_unit_h_scaled_px or round(unit_h_raw * s)
            uw_s = step_quant
        else:
            # 传统模式：量化（Nx/Ny 来自用户配置的角花臂长"占几格"）
            s_quant, step_quant, n_opt = self._quantize_scale(
                E_px=E_px, unit_w_raw=unit_w_raw,
                Nx=corner_arm_tiles_x, Ny=corner_arm_tiles_y,
                scale_range=self.scale_range,
                prefer_s=layout_solution.scale_factor  # 兼容旧解的偏好
            )

            # 同步：唯一缩放因子 + 步长
            s = s_quant
            layout_solution.outer_scale_s = s
            layout_solution.scale_factor = s  # 让旧代码取到相同 s
            
            # 步骤2: 使用量化后的step（已经是整数）
            step_quant = step_quant
            uh_s = round(unit_h_raw * s)
            uw_s = step_quant  # 直接使用量化的step

        # 同步参数到layout_solution
        layout_solution.outer_step_px = step_quant
        layout_solution.outer_unit_h_scaled_px = uh_s
        layout_solution.outer_unit_w_scaled_px = uw_s
        
        # **关键**：同步边框厚度（否则底/右边会错位）
        layout_solution.outer_border_width_px = uh_s
        
        # 步骤3: 角花贴片框S（只用于贴角花图，不参与边避让）
        if outer_corner_asset_path and os.path.exists(outer_corner_asset_path):
            corner_img = Image.open(outer_corner_asset_path)
            corner_w, corner_h = corner_img.size
            S = round(min(corner_w, corner_h) * s)
        else:
            # 回退：使用边框单位高度
            S = uh_s * max(1, outer_corner_units_hint)
        layout_solution.outer_corner_side_px = S
        
        # 步骤4: 沿边避让（核心，不用S）
        Nx = corner_arm_tiles_x
        Ny = corner_arm_tiles_y
        dx = Nx * uw_s
        dy = Ny * uw_s
        
        # 🔧 移除步长整数倍断言：Fixed-N模式使用region_canvas精准填充，不需要dx是步长整数倍
        # assert dx % uw_s == 0, f"dx必须是步长的整数倍: dx={dx}, uw_s={uw_s}"
        # assert dy % uw_s == 0, f"dy必须是步长的整数倍: dy={dy}, uw_s={uw_s}"
        
        # 写回LayoutSolution
        canvas_px = self.cm_to_px(self.canvas_size_cm)
        L = self.cm_to_px(self.bleed_width_cm)
        T = L
        R = canvas_px - L
        B = canvas_px - L
        
        layout_solution.canvas_px = canvas_px
        layout_solution.bleed_px = L
        
        # 步骤5: 外角框坐标（🔧 修复：使用避让距离而不是贴片框大小）
        self.logger.info(f"[角花] 画布参数: canvas_px={canvas_px}, bleed_px={bleed_px}")
        self.logger.info(f"[角花] 基础坐标: L={L}, T={T}, R={R}, B={B}")
        self.logger.info(f"[角花] 角花贴片框: S={S} (基于缩放s={s:.4f})")
        self.logger.info(f"[角花] 🔧 修复：使用避让距离dx={dx}, dy={dy}作为角花区域大小")
        
        # 🔧 角主导方案：每条边单独求B，每个角用自己的S（m·B）
        # 计算每条边的可用跨度和步长B
        edge_spans = {}
        B_per_edge = {}
        
        # 初始估算：用统一的S作为初始避让
        dx_init = dy_init = S
        
        # 计算每条边的可用跨度（减去两端的角花避让）
        edge_spans['top'] = (L + dx_init, R - dx_init)  # 左端+S_TL, 右端-S_TR
        edge_spans['bottom'] = (L + dx_init, R - dx_init)  # 左端+S_BL, 右端-S_BR
        edge_spans['left'] = (T + dy_init, B - dy_init)  # 上端+S_TL, 下端-S_BL
        edge_spans['right'] = (T + dy_init, B - dy_init)  # 上端+S_TR, 下端-S_BR
        
        # 计算每条边的步长B
        for edge, (start, end) in edge_spans.items():
            span_length = end - start
            if span_length > 0:
                B_per_edge[edge] = span_length / float(layout_solution.repeat_count_length)
            else:
                B_per_edge[edge] = 0
                
        self.logger.info(f"[角主导方案] 每条边的步长B: {B_per_edge}")
        
        # 计算每个角的S（使用相邻两边的最小B）
        m = S / float(uw_s) if uw_s > 0 else 0.5  # 从统一S推算m系数
        corner_edge_map = {
            "TL": ("top", "left"),
            "TR": ("top", "right"), 
            "BR": ("bottom", "right"),
            "BL": ("bottom", "left")
        }
        
        S_corner_map = {}
        for corner, (edge1, edge2) in corner_edge_map.items():
            B1 = B_per_edge.get(edge1, 0)
            B2 = B_per_edge.get(edge2, 0)
            if B1 > 0 and B2 > 0:
                B_min = min(B1, B2)
                S_corner = int(round(m * B_min))
                S_corner_map[corner] = S_corner
                self.logger.info(f"[角主导方案] {corner}: B1={B1:.1f}, B2={B2:.1f}, B_min={B_min:.1f}, S={S_corner} (m={m:.4f})")
            else:
                S_corner_map[corner] = S  # 回退到统一S
                self.logger.warning(f"[角主导方案] {corner}: 边步长无效，使用统一S={S}")
        
        # 🔧 改动点A：保存每个角的S_corner_map和B_per_edge到解对象
        layout_solution.outer_corner_S_map_px = S_corner_map
        layout_solution.outer_B_per_edge_px = B_per_edge
        # ✅ 设置别名确保CornerRenderer能读到
        layout_solution.outer_S_per_corner_px = S_corner_map    # 别名1
        layout_solution.outer_corner_S_map_px = S_corner_map    # 别名2（兼容旧读取）
        
        # 设置外边框避让距离（每条边的两端使用相邻角的S）
        layout_solution.outer_corner_offsets_px = {
            "top":    {"left": S_corner_map.get("TL", S), "right": S_corner_map.get("TR", S)},
            "bottom": {"left": S_corner_map.get("BL", S), "right": S_corner_map.get("BR", S)},
            "left":   {"top": S_corner_map.get("TL", S), "bottom": S_corner_map.get("BL", S)},
            "right":  {"top": S_corner_map.get("TR", S), "bottom": S_corner_map.get("BR", S)},
        }
        
        # 重新计算边缘度量（使用实际的角花避让距离）
        avg_dx = (S_corner_map.get("TL", S) + S_corner_map.get("TR", S)) / 2
        avg_dy = (S_corner_map.get("TL", S) + S_corner_map.get("BL", S)) / 2
        layout_solution.outer_edge_metrics = self._calculate_edge_metrics(
            L, T, R, B, int(avg_dx), int(avg_dy), uw_s
        )
        
        # 四角使用各自的S×S尺寸，确保角花填满角框
        layout_solution.outer_corner_boxes = {}
        for corner, S_corner in S_corner_map.items():
            if corner == "TL":
                layout_solution.outer_corner_boxes[corner] = (L, T, L+S_corner, T+S_corner)
            elif corner == "TR":
                layout_solution.outer_corner_boxes[corner] = (R-S_corner, T, R, T+S_corner)
            elif corner == "BR":
                layout_solution.outer_corner_boxes[corner] = (R-S_corner, B-S_corner, R, B)
            elif corner == "BL":
                layout_solution.outer_corner_boxes[corner] = (L, B-S_corner, L+S_corner, B)
        
        self.logger.info(f"[角花] 角花坐标:")
        for corner, box in layout_solution.outer_corner_boxes.items():
            self.logger.info(f"[角花]   {corner}: ({box[0]}, {box[1]}) -> ({box[2]}, {box[3]}) 尺寸={box[2]-box[0]}x{box[3]-box[1]}")
        
        # 步骤6: 边框避让距离日志（已在上面设置）
        self.logger.info(f"[避让] 角花臂长参数: Nx={Nx}, Ny={Ny}")
        self.logger.info(f"[避让] 最终避让距离: dx={dx}, dy={dy} (统一角占地)")
        
        self.logger.info(f"[避让] 边框避让距离:")
        for edge, offsets in layout_solution.outer_corner_offsets_px.items():
            self.logger.info(f"[避让]   {edge}边: {offsets}")
        
        # 步骤6.5: 边缘度量日志（已在上面计算）
        self.logger.info(f"[边缘] 边框可铺区域计算:")
        for edge, metrics in layout_solution.outer_edge_metrics.items():
            self.logger.info(f"[边缘]   {edge}边: 长度={metrics['length']}px, 砖数={metrics['count']}")
            if metrics['length'] > 0:
                actual_tiles = metrics['length'] // uw_s
                self.logger.info(f"[边缘]   {edge}边: 理论砖数={actual_tiles} (长度{metrics['length']}÷步长{uw_s})")
        
# 步骤7: 内边框处理（Fixed‑N 下严格使用本层步长 B_inner）
        if hasattr(layout_solution, 'inner_border_width_px') and layout_solution.inner_border_width_px > 0:
            # === 关键修复：不要再用外层 s 覆盖；优先使用 _solve_fixed_n_mode 产出的 B_inner ===
            inner_uw_s = int(round(getattr(layout_solution, "inner_step_px", 0)))  # 这里应该已经是闭式解的 B_inner
            if inner_uw_s <= 0:
                # 兜底：若没有 step，才按当前层已有的 s 反推（仍是"本层"而非外层）
                fallback_s = float(getattr(layout_solution, "inner_scale_s", 0.0)) or float(getattr(layout_solution, "outer_scale_s", 0.0)) or float(s)
                inner_uw_s = int(round(unit_w_raw * fallback_s))
                layout_solution.inner_step_px = inner_uw_s  # 写回

            # 本层缩放因子（切向）：s_inner = B_inner / inner_w_raw（使用内层单元尺寸）
            inner_w_raw = getattr(layout_solution, "inner_unit_w_px", unit_w_raw)
            inner_h_raw = getattr(layout_solution, "inner_unit_h_px", unit_h_raw)
            s_inner = inner_uw_s / float(inner_w_raw)
            inner_uh_s = int(round(inner_h_raw * s_inner))
            layout_solution.inner_scale_s = s_inner
            layout_solution.inner_unit_w_scaled_px = inner_uw_s
            layout_solution.inner_unit_h_scaled_px = inner_uh_s
            # 厚度记录（不参与角花缩放计算）
            layout_solution.inner_border_width_px = inner_uh_s
            
            # 诊断日志：本层关键参数
            self.logger.info(f"[Fixed‑N/CornerGeom] inner: step(B)={inner_uw_s}, s={s_inner:.4f}, uh_s={inner_uh_s}, from=solve_fixed_n")

            # —— 内边框（按边独立方案）——
            # 1) 该层的角花基准尺寸：优先角花素材像素，回退 uh_s * units_hint（使用"本层"的 s_inner）
            inner_S0 = self._corner_side_from_asset(
                s_layer=s_inner, uh_s=inner_uh_s,
                asset_path=inner_corner_asset_path,
                units_hint=inner_corner_units_hint,
            )

            # 2) 计算内边框四边坐标（基于前一层累计内缩）
            inner_L = L + layout_solution.outer_border_width_px
            inner_T = inner_L
            inner_R = canvas_px - inner_L
            inner_B = canvas_px - inner_L

            # 3) 每条边的有效跨度（先用统一避让作初值，后续会被 corner-S 回填）
            inner_edge_spans = {}
            inner_B_per_edge = {}

            inner_dx_init = inner_dy_init = inner_S0
            inner_edge_spans['top']    = (inner_L + inner_dx_init, inner_R - inner_dx_init)
            inner_edge_spans['bottom'] = (inner_L + inner_dx_init, inner_R - inner_dx_init)
            inner_edge_spans['left']   = (inner_T + inner_dy_init, inner_B - inner_dy_init)
            inner_edge_spans['right']  = (inner_T + inner_dy_init, inner_B - inner_dy_init)

            # 用"本层 repeat_count_length = n"求每边步长 B_edge = L_edge / n
            for edge, (start, end) in inner_edge_spans.items():
                span_length = end - start
                inner_B_per_edge[edge] = (span_length / float(layout_solution.repeat_count_length)) if span_length > 0 else 0.0
            self.logger.info(f"[内边框按边独立] 每条边的步长B: {inner_B_per_edge}")

            # 4) 线性倍率：m_inner = S0 / B_inner（注意这里的 B_inner == inner_uw_s）
            inner_m = (inner_S0 / float(inner_uw_s)) if inner_uw_s > 0 else 1.0

            # 5) 各角 S_corner = round(m_inner * min(B_edge1,B_edge2))
            corner_edge_map = {"TL": ("top","left"), "TR": ("top","right"),
                               "BR": ("bottom","right"), "BL": ("bottom","left")}
            inner_S_corner_map = {}
            for corner, (e1, e2) in corner_edge_map.items():
                B1 = inner_B_per_edge.get(e1, 0.0)
                B2 = inner_B_per_edge.get(e2, 0.0)
                if B1 > 0 and B2 > 0:
                    B_min = min(B1, B2)
                    Sc = int(round(inner_m * B_min))
                    inner_S_corner_map[corner] = Sc
                    self.logger.info(f"[内边框按边独立] {corner}: B1={B1:.1f}, B2={B2:.1f}, B_min={B_min:.1f}, S={Sc} (m={inner_m:.4f})")
                else:
                    inner_S_corner_map[corner] = inner_S0
                    self.logger.warning(f"[内边框按边独立] {corner}: 边步长无效，使用统一S={inner_S0}")

            # 6) 保存映射/别名，回填 offsets，用这些真实 S 来重新计算边缘度量
            layout_solution.inner_B_per_edge_px = inner_B_per_edge
            layout_solution.inner_S_per_corner_px = inner_S_corner_map         # CornerRenderer 读取这个
            layout_solution.inner_corner_S_map_px = inner_S_corner_map         # 兼容名

            layout_solution.inner_corner_offsets_px = {
                "top":    {"left": inner_S_corner_map.get("TL", inner_S0), "right": inner_S_corner_map.get("TR", inner_S0)},
                "bottom": {"left": inner_S_corner_map.get("BL", inner_S0), "right": inner_S_corner_map.get("BR", inner_S0)},
                "left":   {"top": inner_S_corner_map.get("TL", inner_S0), "bottom": inner_S_corner_map.get("BL", inner_S0)},
                "right":  {"top": inner_S_corner_map.get("TR", inner_S0), "bottom": inner_S_corner_map.get("BR", inner_S0)},
            }

            inner_avg_dx = (inner_S_corner_map.get("TL", inner_S0) + inner_S_corner_map.get("TR", inner_S0)) / 2
            inner_avg_dy = (inner_S_corner_map.get("TL", inner_S0) + inner_S_corner_map.get("BL", inner_S0)) / 2
            layout_solution.inner_edge_metrics = self._calculate_edge_metrics(
                inner_L, inner_T, inner_R, inner_B, int(inner_avg_dx), int(inner_avg_dy), inner_uw_s
            )

            # 7) 角框 = 用各自 S 来生成四个框（CornerRenderer 将直接填满这些框）
            layout_solution.inner_corner_side_px = int(round(sum(inner_S_corner_map.values())/4))  # 仅作兼容
            layout_solution.inner_corner_boxes = {
                "TL": (inner_L,                   inner_T,                   inner_L + inner_S_corner_map["TL"], inner_T + inner_S_corner_map["TL"]),
                "TR": (inner_R - inner_S_corner_map["TR"], inner_T,          inner_R,                             inner_T + inner_S_corner_map["TR"]),
                "BR": (inner_R - inner_S_corner_map["BR"], inner_B - inner_S_corner_map["BR"], inner_R,           inner_B),
                "BL": (inner_L,                   inner_B - inner_S_corner_map["BL"], inner_L + inner_S_corner_map["BL"], inner_B),
            }

            self.logger.info(f"内边框按边独立处理完成: S0={inner_S0}, m={inner_m:.4f}, S_map={inner_S_corner_map}")
        
# 步骤9: 第三层边框处理（border3）（Fixed‑N 下严格使用本层步长 B_border3）
        if hasattr(layout_solution, 'border3_width_px') and layout_solution.border3_width_px > 0:
            # === 关键修复：不要再用外层 s 覆盖；优先使用 _solve_fixed_n_mode 产出的 B_border3 ===
            border3_uw_s = int(round(getattr(layout_solution, "border3_step_px", 0)))  # 这里应该已经是闭式解的 B_border3
            if border3_uw_s <= 0:
                # 兜底：若没有 step，才按当前层已有的 s 反推（仍是"本层"而非外层）
                fallback_s = float(getattr(layout_solution, "border3_scale_s", 0.0)) or float(getattr(layout_solution, "outer_scale_s", 0.0)) or float(s)
                border3_uw_s = int(round(unit_w_raw * fallback_s))
                layout_solution.border3_step_px = border3_uw_s  # 写回

            # 本层缩放因子（切向）：s_border3 = B_border3 / border3_w_raw（使用第三层单元尺寸）
            border3_w_raw = getattr(layout_solution, "border3_unit_w_px", unit_w_raw)
            border3_h_raw = getattr(layout_solution, "border3_unit_h_px", unit_h_raw)
            s_border3 = border3_uw_s / float(border3_w_raw)
            border3_uh_s = int(round(border3_h_raw * s_border3))
            layout_solution.border3_scale_s = s_border3
            layout_solution.border3_unit_w_scaled_px = border3_uw_s
            layout_solution.border3_unit_h_scaled_px = border3_uh_s
            # 厚度记录（不参与角花缩放计算）
            layout_solution.border3_width_px = border3_uh_s
            
            # 诊断日志：本层关键参数
            self.logger.info(f"[Fixed‑N/CornerGeom] border3: step(B)={border3_uw_s}, s={s_border3:.4f}, uh_s={border3_uh_s}, from=solve_fixed_n")

            # 计算第三层基准矩形（基于前两层累积内缩量）
            border3_inset = layout_solution.outer_border_width_px + layout_solution.inner_border_width_px
            border3_L = L + border3_inset
            border3_T = border3_L
            border3_R = canvas_px - border3_L
            border3_B = canvas_px - border3_L

            # —— 第三层边框（按边独立方案）——
            # 1) 该层的角花基准尺寸：优先角花素材像素，回退 uh_s * units_hint（使用"本层"的 s_border3）
            border3_S0 = self._corner_side_from_asset(
                s_layer=s_border3, uh_s=border3_uh_s,
                asset_path=border3_corner_asset_path,
                units_hint=border3_corner_units_hint,
            )

            # 2) 每条边的有效跨度（先用统一避让作初值，后续会被 corner-S 回填）
            border3_edge_spans = {}
            border3_B_per_edge = {}

            border3_dx_init = border3_dy_init = border3_S0
            border3_edge_spans['top']    = (border3_L + border3_dx_init, border3_R - border3_dx_init)
            border3_edge_spans['bottom'] = (border3_L + border3_dx_init, border3_R - border3_dx_init)
            border3_edge_spans['left']   = (border3_T + border3_dy_init, border3_B - border3_dy_init)
            border3_edge_spans['right']  = (border3_T + border3_dy_init, border3_B - border3_dy_init)

            # 用"本层 repeat_count_length = n"求每边步长 B_edge = L_edge / n
            for edge, (start, end) in border3_edge_spans.items():
                span_length = end - start
                border3_B_per_edge[edge] = (span_length / float(layout_solution.repeat_count_length)) if span_length > 0 else 0.0
            self.logger.info(f"[第三层按边独立] 每条边的步长B: {border3_B_per_edge}")

            # 3) 线性倍率：m_border3 = S0 / B_border3（注意这里的 B_border3 == border3_uw_s）
            border3_m = (border3_S0 / float(border3_uw_s)) if border3_uw_s > 0 else 1.0

            # 4) 各角 S_corner = round(m_border3 * min(B_edge1,B_edge2))
            corner_edge_map = {"TL": ("top","left"), "TR": ("top","right"),
                               "BR": ("bottom","right"), "BL": ("bottom","left")}
            border3_S_corner_map = {}
            for corner, (e1, e2) in corner_edge_map.items():
                B1 = border3_B_per_edge.get(e1, 0.0)
                B2 = border3_B_per_edge.get(e2, 0.0)
                if B1 > 0 and B2 > 0:
                    B_min = min(B1, B2)
                    Sc = int(round(border3_m * B_min))
                    border3_S_corner_map[corner] = Sc
                    self.logger.info(f"[第三层按边独立] {corner}: B1={B1:.1f}, B2={B2:.1f}, B_min={B_min:.1f}, S={Sc} (m={border3_m:.4f})")
                else:
                    border3_S_corner_map[corner] = border3_S0
                    self.logger.warning(f"[第三层按边独立] {corner}: 边步长无效，使用统一S={border3_S0}")

            # 5) 保存映射/别名，回填 offsets，用这些真实 S 来重新计算边缘度量
            layout_solution.border3_B_per_edge_px = border3_B_per_edge
            layout_solution.border3_S_per_corner_px = border3_S_corner_map         # CornerRenderer 读取这个
            layout_solution.border3_corner_S_map_px = border3_S_corner_map         # 兼容名

            layout_solution.border3_corner_offsets_px = {
                "top":    {"left": border3_S_corner_map.get("TL", border3_S0), "right": border3_S_corner_map.get("TR", border3_S0)},
                "bottom": {"left": border3_S_corner_map.get("BL", border3_S0), "right": border3_S_corner_map.get("BR", border3_S0)},
                "left":   {"top": border3_S_corner_map.get("TL", border3_S0), "bottom": border3_S_corner_map.get("BL", border3_S0)},
                "right":  {"top": border3_S_corner_map.get("TR", border3_S0), "bottom": border3_S_corner_map.get("BR", border3_S0)},
            }

            border3_avg_dx = (border3_S_corner_map.get("TL", border3_S0) + border3_S_corner_map.get("TR", border3_S0)) / 2
            border3_avg_dy = (border3_S_corner_map.get("TL", border3_S0) + border3_S_corner_map.get("BL", border3_S0)) / 2
            layout_solution.border3_edge_metrics = self._calculate_edge_metrics(
                border3_L, border3_T, border3_R, border3_B, int(border3_avg_dx), int(border3_avg_dy), border3_uw_s
            )

            # 6) 角框 = 用各自 S 来生成四个框（CornerRenderer 将直接填满这些框）
            layout_solution.border3_corner_side_px = int(round(sum(border3_S_corner_map.values())/4))  # 仅作兼容
            layout_solution.border3_corner_boxes = {
                "TL": (border3_L,                     border3_T,                     border3_L + border3_S_corner_map["TL"], border3_T + border3_S_corner_map["TL"]),
                "TR": (border3_R - border3_S_corner_map["TR"], border3_T,            border3_R,                               border3_T + border3_S_corner_map["TR"]),
                "BR": (border3_R - border3_S_corner_map["BR"], border3_B - border3_S_corner_map["BR"], border3_R,             border3_B),
                "BL": (border3_L,                     border3_B - border3_S_corner_map["BL"], border3_L + border3_S_corner_map["BL"], border3_B),
            }

            self.logger.info(f"第三层按边独立处理完成: S0={border3_S0}, m={border3_m:.4f}, S_map={border3_S_corner_map}")
        
# 步骤10: 第四层边框处理（border4）（Fixed‑N 下严格使用本层步长 B_border4）
        if hasattr(layout_solution, 'border4_width_px') and layout_solution.border4_width_px > 0:
            # === 关键修复：不要再用外层 s 覆盖；优先使用 _solve_fixed_n_mode 产出的 B_border4 ===
            border4_uw_s = int(round(getattr(layout_solution, "border4_step_px", 0)))  # 这里应该已经是闭式解的 B_border4
            if border4_uw_s <= 0:
                # 兜底：若没有 step，才按当前层已有的 s 反推（仍是"本层"而非外层）
                fallback_s = float(getattr(layout_solution, "border4_scale_s", 0.0)) or float(getattr(layout_solution, "outer_scale_s", 0.0)) or float(s)
                border4_uw_s = int(round(unit_w_raw * fallback_s))
                layout_solution.border4_step_px = border4_uw_s  # 写回

            # 本层缩放因子（切向）：s_border4 = B_border4 / border4_w_raw（使用第四层单元尺寸）
            border4_w_raw = getattr(layout_solution, "border4_unit_w_px", unit_w_raw)
            border4_h_raw = getattr(layout_solution, "border4_unit_h_px", unit_h_raw)
            s_border4 = border4_uw_s / float(border4_w_raw)
            border4_uh_s = int(round(border4_h_raw * s_border4))
            layout_solution.border4_scale_s = s_border4
            layout_solution.border4_unit_w_scaled_px = border4_uw_s
            layout_solution.border4_unit_h_scaled_px = border4_uh_s
            # 厚度记录（不参与角花缩放计算）
            layout_solution.border4_width_px = border4_uh_s
            
            # 诊断日志：本层关键参数
            self.logger.info(f"[Fixed‑N/CornerGeom] border4: step(B)={border4_uw_s}, s={s_border4:.4f}, uh_s={border4_uh_s}, from=solve_fixed_n")

            # 计算第四层基准矩形（基于前三层累积内缩量）
            border4_inset = layout_solution.outer_border_width_px + layout_solution.inner_border_width_px + layout_solution.border3_width_px
            border4_L = L + border4_inset
            border4_T = border4_L
            border4_R = canvas_px - border4_L
            border4_B = canvas_px - border4_L

            # —— 第四层边框（按边独立方案）——
            # 1) 该层的角花基准尺寸：优先角花素材像素，回退 uh_s * units_hint（使用"本层"的 s_border4）
            border4_S0 = self._corner_side_from_asset(
                s_layer=s_border4, uh_s=border4_uh_s,
                asset_path=border4_corner_asset_path,
                units_hint=border4_corner_units_hint,
            )

            # 2) 每条边的有效跨度（先用统一避让作初值，后续会被 corner-S 回填）
            border4_edge_spans = {}
            border4_B_per_edge = {}

            border4_dx_init = border4_dy_init = border4_S0
            border4_edge_spans['top']    = (border4_L + border4_dx_init, border4_R - border4_dx_init)
            border4_edge_spans['bottom'] = (border4_L + border4_dx_init, border4_R - border4_dx_init)
            border4_edge_spans['left']   = (border4_T + border4_dy_init, border4_B - border4_dy_init)
            border4_edge_spans['right']  = (border4_T + border4_dy_init, border4_B - border4_dy_init)

            # 用"本层 repeat_count_length = n"求每边步长 B_edge = L_edge / n
            for edge, (start, end) in border4_edge_spans.items():
                span_length = end - start
                border4_B_per_edge[edge] = (span_length / float(layout_solution.repeat_count_length)) if span_length > 0 else 0.0
            self.logger.info(f"[第四层按边独立] 每条边的步长B: {border4_B_per_edge}")

            # 3) 线性倍率：m_border4 = S0 / B_border4（注意这里的 B_border4 == border4_uw_s）
            border4_m = (border4_S0 / float(border4_uw_s)) if border4_uw_s > 0 else 1.0

            # 4) 各角 S_corner = round(m_border4 * min(B_edge1,B_edge2))
            corner_edge_map = {"TL": ("top","left"), "TR": ("top","right"),
                               "BR": ("bottom","right"), "BL": ("bottom","left")}
            border4_S_corner_map = {}
            for corner, (e1, e2) in corner_edge_map.items():
                B1 = border4_B_per_edge.get(e1, 0.0)
                B2 = border4_B_per_edge.get(e2, 0.0)
                if B1 > 0 and B2 > 0:
                    B_min = min(B1, B2)
                    Sc = int(round(border4_m * B_min))
                    border4_S_corner_map[corner] = Sc
                    self.logger.info(f"[第四层按边独立] {corner}: B1={B1:.1f}, B2={B2:.1f}, B_min={B_min:.1f}, S={Sc} (m={border4_m:.4f})")
                else:
                    border4_S_corner_map[corner] = border4_S0
                    self.logger.warning(f"[第四层按边独立] {corner}: 边步长无效，使用统一S={border4_S0}")

            # 5) 保存映射/别名，回填 offsets，用这些真实 S 来重新计算边缘度量
            layout_solution.border4_B_per_edge_px = border4_B_per_edge
            layout_solution.border4_S_per_corner_px = border4_S_corner_map         # CornerRenderer 读取这个
            layout_solution.border4_corner_S_map_px = border4_S_corner_map         # 兼容名

            layout_solution.border4_corner_offsets_px = {
                "top":    {"left": border4_S_corner_map.get("TL", border4_S0), "right": border4_S_corner_map.get("TR", border4_S0)},
                "bottom": {"left": border4_S_corner_map.get("BL", border4_S0), "right": border4_S_corner_map.get("BR", border4_S0)},
                "left":   {"top": border4_S_corner_map.get("TL", border4_S0), "bottom": border4_S_corner_map.get("BL", border4_S0)},
                "right":  {"top": border4_S_corner_map.get("TR", border4_S0), "bottom": border4_S_corner_map.get("BR", border4_S0)},
            }

            border4_avg_dx = (border4_S_corner_map.get("TL", border4_S0) + border4_S_corner_map.get("TR", border4_S0)) / 2
            border4_avg_dy = (border4_S_corner_map.get("TL", border4_S0) + border4_S_corner_map.get("BL", border4_S0)) / 2
            layout_solution.border4_edge_metrics = self._calculate_edge_metrics(
                border4_L, border4_T, border4_R, border4_B, int(border4_avg_dx), int(border4_avg_dy), border4_uw_s
            )

            # 6) 角框 = 用各自 S 来生成四个框（CornerRenderer 将直接填满这些框）
            layout_solution.border4_corner_side_px = int(round(sum(border4_S_corner_map.values())/4))  # 仅作兼容
            layout_solution.border4_corner_boxes = {
                "TL": (border4_L,                     border4_T,                     border4_L + border4_S_corner_map["TL"], border4_T + border4_S_corner_map["TL"]),
                "TR": (border4_R - border4_S_corner_map["TR"], border4_T,            border4_R,                               border4_T + border4_S_corner_map["TR"]),
                "BR": (border4_R - border4_S_corner_map["BR"], border4_B - border4_S_corner_map["BR"], border4_R,             border4_B),
                "BL": (border4_L,                     border4_B - border4_S_corner_map["BL"], border4_L + border4_S_corner_map["BL"], border4_B),
            }

            self.logger.info(f"第四层按边独立处理完成: S0={border4_S0}, m={border4_m:.4f}, S_map={border4_S_corner_map}")
        
        # 步骤11: 方向映射（修正1：正确的left边旋转角度）
        layout_solution.edge_rotation = {"top": 0, "right": 270, "bottom": 180, "left": 90}
        layout_solution.corner_rotation = {"TL": 0, "TR": 270, "BR": 180, "BL": 90}
        
        # 记录关键参数（用于验收）
        self.logger.info(f"专家方案几何参数: s={s:.4f}, uh_s={uh_s}, uw_s={uw_s}(step), S={S}, dx={dx}, dy={dy}")
        
        # 🔧 专家方案修复验证：统一缩放因子和角占地尺寸
        self.logger.info("=" * 80)
        self.logger.info("🔧 专家方案修复验证报告:")
        self.logger.info(f"  外边框: 缩放因子={s:.4f}, 步长={uw_s}, 角花尺寸={S}, 统一角占地={dx}")
        
        if hasattr(layout_solution, 'inner_corner_offsets_px') and layout_solution.inner_corner_offsets_px:
            inner_area = layout_solution.inner_corner_offsets_px["top"]["left"]
            self.logger.info(f"  内边框: 缩放因子={layout_solution.inner_scale_s:.4f}, 步长={layout_solution.inner_step_px}, 统一角占地={inner_area}")
        
        if hasattr(layout_solution, 'border3_corner_offsets_px') and layout_solution.border3_corner_offsets_px:
            b3_area = layout_solution.border3_corner_offsets_px["top"]["left"]
            self.logger.info(f"  边框3: 缩放因子={layout_solution.border3_scale_s:.4f}, 步长={layout_solution.border3_step_px}, 统一角占地={b3_area}")
        
        if hasattr(layout_solution, 'border4_corner_offsets_px') and layout_solution.border4_corner_offsets_px:
            b4_area = layout_solution.border4_corner_offsets_px["top"]["left"]
            self.logger.info(f"  边框4: 缩放因子={layout_solution.border4_scale_s:.4f}, 步长={layout_solution.border4_step_px}, 统一角占地={b4_area}")
        
        self.logger.info("✓ 专家方案修复完成：所有层使用协调的缩放因子和统一的角占地尺寸")
        self.logger.info("=" * 80)
        
        return layout_solution
    
    def _calculate_edge_metrics(self, L, T, R, B, dx, dy, step):
        """
        计算边缘度量：每条边的可用长度与应放置的砖块数量
        用于误差扩散式对齐
        
        Returns:
            Dict[str, Dict[str, int]]: {"top": {"length": xxx, "count": xxx}, ...}
        """
        import math
        
        # 计算每条边的可用长度
        length_top = max(0, (R - dx) - (L + dx))
        length_right = max(0, (B - dy) - (T + dy)) 
        length_bottom = max(0, (R - dx) - (L + dx))  # 与顶边相同
        length_left = max(0, (B - dy) - (T + dy))    # 与右边相同
        
        # 计算应放置的砖块数量（ceil确保末端对齐）
        count_top = max(1, math.ceil(length_top / step)) if length_top > 0 else 0
        count_right = max(1, math.ceil(length_right / step)) if length_right > 0 else 0
        count_bottom = max(1, math.ceil(length_bottom / step)) if length_bottom > 0 else 0
        count_left = max(1, math.ceil(length_left / step)) if length_left > 0 else 0
        
        return {
            "top": {"length": length_top, "count": count_top},
            "right": {"length": length_right, "count": count_right},
            "bottom": {"length": length_bottom, "count": count_bottom},
            "left": {"length": length_left, "count": count_left},
        }

    def _validate_corner_geometry(self, layout: LayoutSolution):
        """验证角花几何约束和坐标合理性"""
        canvas_px = layout.canvas_px
        
        # 验证外角花
        if layout.outer_corner_side_px > 0:
            assert layout.outer_corner_side_px % layout.outer_unit_h_scaled_px == 0
            
            # 验证外角坐标在画布范围内
            for corner_name, box in layout.outer_corner_boxes.items():
                x1, y1, x2, y2 = box
                assert 0 <= x1 < x2 <= canvas_px, f"{corner_name}外角X坐标越界: {box}"
                assert 0 <= y1 < y2 <= canvas_px, f"{corner_name}外角Y坐标越界: {box}"
            
            self.logger.info(f"外角花验证通过: S={layout.outer_corner_side_px}, uh_s={layout.outer_unit_h_scaled_px}")
        
        # 验证内角花
        if hasattr(layout, 'inner_corner_side_px') and layout.inner_corner_side_px > 0:
            assert layout.inner_corner_side_px % layout.inner_unit_h_scaled_px == 0
            
            if hasattr(layout, 'inner_corner_boxes') and layout.inner_corner_boxes:
                for corner_name, box in layout.inner_corner_boxes.items():
                    x1, y1, x2, y2 = box
                    assert 0 <= x1 < x2 <= canvas_px, f"{corner_name}内角X坐标越界: {box}"
                    assert 0 <= y1 < y2 <= canvas_px, f"{corner_name}内角Y坐标越界: {box}"
            
            self.logger.info(f"内角花验证通过: inner_S={layout.inner_corner_side_px}")
        
        self.logger.info("角花几何验证全部通过")
    
    def _round_to_multiple(self, value: int, multiple: int) -> int:
        """将值舍入到指定倍数的最近整数"""
        if multiple <= 0:
            return value
        return round(value / multiple) * multiple

    def _solve_fixed_n_mode(self,
                          unit_box: UnitBox,
                          *,
                          inner_unit_box: Optional[UnitBox],
                          border3_unit_box: Optional[UnitBox],
                          border4_unit_box: Optional[UnitBox],
                          outer_tiles_per_edge: int,
                          inner_tiles_per_edge: int,
                          border3_tiles_per_edge: int,
                          border4_tiles_per_edge: int,
                          outer_corner_units_hint: int,
                          inner_corner_units_hint: int,
                          border3_corner_units_hint: int,
                          border4_corner_units_hint: int,
                          outer_border_rows: int,
                          inner_border_rows: int,
                          border3_rows: int,
                          border4_rows: int,
                          preserve_thickness: bool) -> LayoutSolution:
        """
        Fixed-N模式求解器
        使用闭式解公式：B = canvas_edge / (n + 4*c_u), S = c_u * B
        """
        self.logger.info("=== Fixed-N模式求解开始 ===")
        self.logger.info(f"每边条带数量: outer={outer_tiles_per_edge}, inner={inner_tiles_per_edge}")
        self.logger.info(f"角花单位数: outer={outer_corner_units_hint}, inner={inner_corner_units_hint}")
        
        # 确定每层的原始单元尺寸（无则回退到 outer）
        outer_w_raw, outer_h_raw = unit_box.width, unit_box.height
        inner_w_raw = (inner_unit_box.width  if inner_unit_box  else outer_w_raw)
        inner_h_raw = (inner_unit_box.height if inner_unit_box  else outer_h_raw)
        b3_w_raw    = (border3_unit_box.width  if border3_unit_box else outer_w_raw)
        b3_h_raw    = (border3_unit_box.height if border3_unit_box else outer_h_raw)
        b4_w_raw    = (border4_unit_box.width  if border4_unit_box else outer_w_raw)
        b4_h_raw    = (border4_unit_box.height if border4_unit_box else outer_h_raw)
        
        # 基础参数
        canvas_px = self.cm_to_px(self.canvas_size_cm)
        bleed_px = self.cm_to_px(self.bleed_width_cm)
        
        # 外层可用边长
        canvas_edge_px = canvas_px - 2 * bleed_px
        self.logger.info(f"画布边长: {canvas_px}px, 出血: {bleed_px}px, 可用边长: {canvas_edge_px}px")
        
        # 外层闭式解计算
        n_outer = outer_tiles_per_edge
        c_u_outer = outer_corner_units_hint
        B_outer = canvas_edge_px / (n_outer + 2 * c_u_outer)
        S_outer = c_u_outer * B_outer
        
        self.logger.info(f"外层计算: B={B_outer:.2f}px, S={S_outer:.2f}px")
        
        # 取整
        B_outer_px = max(1, int(round(B_outer)))
        S_outer_px = max(1, int(round(S_outer)))
        
        # 外层厚度：使用素材原始高度或按比例（使用本层单元尺寸）
        if preserve_thickness:
            outer_border_width_px = outer_h_raw  # 保持原始厚度
            outer_scale_s = B_outer_px / outer_w_raw  # 只计算切向缩放系数
        else:
            # 等比缩放
            outer_scale_s = B_outer_px / outer_w_raw
            outer_border_width_px = max(1, int(round(outer_h_raw * outer_scale_s)))
        
        outer_uh_s = int(round(outer_h_raw * outer_scale_s))
        self.logger.info(
            f"[Fixed-N] outer (b0,h0)={outer_w_raw}x{outer_h_raw}, B={B_outer_px}, s={outer_scale_s:.4f}, "
            f"bw={'preserve→'+str(outer_h_raw) if preserve_thickness else f'{outer_h_raw}->{outer_uh_s}'}"
        )
        
        # 内层可用边长（扣除外层厚度）
        inner_edge_px = canvas_edge_px - 2 * outer_border_width_px
        
        # 内层闭式解计算
        n_inner = inner_tiles_per_edge
        c_u_inner = inner_corner_units_hint
        if inner_edge_px > 0 and (n_inner + 2 * c_u_inner) > 0:
            B_inner = inner_edge_px / (n_inner + 2 * c_u_inner)
            S_inner = c_u_inner * B_inner
            B_inner_px = max(1, int(round(B_inner)))
            S_inner_px = max(1, int(round(S_inner)))
            
            if preserve_thickness:
                inner_border_width_px = inner_h_raw
                inner_scale_s = B_inner_px / inner_w_raw
            else:
                inner_scale_s = B_inner_px / inner_w_raw
                inner_border_width_px = max(1, int(round(inner_h_raw * inner_scale_s)))
            
            inner_uh_s = int(round(inner_h_raw * inner_scale_s))
            self.logger.info(
                f"[Fixed-N] inner (b0,h0)={inner_w_raw}x{inner_h_raw}, B={B_inner_px}, s={inner_scale_s:.4f}, "
                f"bw={'preserve→'+str(inner_h_raw) if preserve_thickness else f'{inner_h_raw}->{inner_uh_s}'}"
            )
        else:
            B_inner_px = S_inner_px = inner_border_width_px = 0
            inner_scale_s = 0.0
            inner_uh_s = 0
            self.logger.info(f"[Fixed-N] inner: 无可用空间，跳过")
        
        # 第三层计算
        border3_edge_px = max(0, inner_edge_px - 2 * inner_border_width_px)
        n_border3 = border3_tiles_per_edge
        c_u_border3 = border3_corner_units_hint
        if border3_edge_px > 0 and (n_border3 + 2 * c_u_border3) > 0:
            B_border3 = border3_edge_px / (n_border3 + 2 * c_u_border3)
            S_border3 = c_u_border3 * B_border3
            B_border3_px = max(1, int(round(B_border3)))
            S_border3_px = max(1, int(round(S_border3)))
            
            if preserve_thickness:
                border3_width_px = b3_h_raw
                border3_scale_s = B_border3_px / b3_w_raw
            else:
                border3_scale_s = B_border3_px / b3_w_raw
                border3_width_px = max(1, int(round(b3_h_raw * border3_scale_s)))
            
            b3_uh_s = int(round(b3_h_raw * border3_scale_s))
            self.logger.info(
                f"[Fixed-N] border3 (b0,h0)={b3_w_raw}x{b3_h_raw}, B={B_border3_px}, s={border3_scale_s:.4f}, "
                f"bw={'preserve→'+str(b3_h_raw) if preserve_thickness else f'{b3_h_raw}->{b3_uh_s}'}"
            )
        else:
            B_border3_px = S_border3_px = border3_width_px = 0
            border3_scale_s = 0.0
            b3_uh_s = 0
            self.logger.info(f"[Fixed-N] border3: 无可用空间，跳过")
        
        # 第四层计算
        border4_edge_px = max(0, border3_edge_px - 2 * border3_width_px)
        n_border4 = border4_tiles_per_edge
        c_u_border4 = border4_corner_units_hint
        if border4_edge_px > 0 and (n_border4 + 2 * c_u_border4) > 0:
            B_border4 = border4_edge_px / (n_border4 + 2 * c_u_border4)
            S_border4 = c_u_border4 * B_border4
            B_border4_px = max(1, int(round(B_border4)))
            S_border4_px = max(1, int(round(S_border4)))
            
            if preserve_thickness:
                border4_width_px = b4_h_raw
                border4_scale_s = B_border4_px / b4_w_raw
            else:
                border4_scale_s = B_border4_px / b4_w_raw
                border4_width_px = max(1, int(round(b4_h_raw * border4_scale_s)))
            
            b4_uh_s = int(round(b4_h_raw * border4_scale_s))
            self.logger.info(
                f"[Fixed-N] border4 (b0,h0)={b4_w_raw}x{b4_h_raw}, B={B_border4_px}, s={border4_scale_s:.4f}, "
                f"bw={'preserve→'+str(b4_h_raw) if preserve_thickness else f'{b4_h_raw}->{b4_uh_s}'}"
            )
        else:
            B_border4_px = S_border4_px = border4_width_px = 0
            border4_scale_s = 0.0
            b4_uh_s = 0
            self.logger.info(f"[Fixed-N] border4: 无可用空间，跳过")
        
        # 中心区域计算
        center_size_px = max(0, border4_edge_px - 2 * border4_width_px)
        
        self.logger.info(f"最终中心区域: {center_size_px}px ({self.px_to_cm(center_size_px):.1f}cm)")
        
        # 构建LayoutSolution
        solution = LayoutSolution(
            scale_factor=outer_scale_s,
            repeat_count_length=n_outer,
            row_count=outer_border_rows,
            outer_border_width_px=outer_border_width_px,
            center_size_px=center_size_px,
            
            # 角空白参数（Fixed-N模式下由角花尺寸决定）
            outer_corner_effective_px=S_outer_px,
            inner_corner_effective_px=S_inner_px,
            border3_corner_effective_px=S_border3_px,
            border4_corner_effective_px=S_border4_px,
            
            # 有效边长
            outer_border_effective_length_px=canvas_edge_px - 2 * S_outer_px,
            inner_border_effective_length_px=inner_edge_px - 2 * S_inner_px if inner_edge_px > 0 else 0,
            border3_effective_length_px=border3_edge_px - 2 * S_border3_px if border3_edge_px > 0 else 0,
            border4_effective_length_px=border4_edge_px - 2 * S_border4_px if border4_edge_px > 0 else 0,
            
            # 各层厚度
            border3_width_px=border3_width_px,
            border4_width_px=border4_width_px,
            inner_border_width_px=inner_border_width_px,
            
            # 相位参数（Fixed-N模式下为0）
            phase_offsets={"top": 0.0, "right": 0.0, "bottom": 0.0, "left": 0.0},
            mirror_parities={"top": 1, "right": 1, "bottom": 1, "left": 1},
            
            # 质量评估
            quality_score=1.0,  # Fixed-N模式质量固定为满分
            warnings=[],
            
            # 边框行数
            outer_border_rows=outer_border_rows,
            inner_border_rows=inner_border_rows,
            border3_rows=border3_rows,
            border4_rows=border4_rows,
            
            # 步长和角花参数
            outer_step_px=B_outer_px,
            outer_corner_side_px=S_outer_px,
            inner_step_px=B_inner_px,
            inner_corner_side_px=S_inner_px,
            
            # 缩放因子
            outer_scale_s=outer_scale_s,
            inner_scale_s=inner_scale_s,
            border3_scale_s=border3_scale_s,
            border4_scale_s=border4_scale_s,
            
            # 第三/四层参数
            border3_step_px=B_border3_px,
            border3_corner_side_px=S_border3_px,
            border4_step_px=B_border4_px,
            border4_corner_side_px=S_border4_px,
            
            # 基础参数
            canvas_px=canvas_px,
            bleed_px=bleed_px,
            
            # 为角花几何计算提供必要字段（使用真正的缩放后单元尺寸）
            outer_unit_h_scaled_px=outer_uh_s,
            outer_unit_w_scaled_px=B_outer_px,
            inner_unit_h_scaled_px=inner_uh_s,
            inner_unit_w_scaled_px=B_inner_px,
            border3_unit_h_scaled_px=b3_uh_s,
            border3_unit_w_scaled_px=B_border3_px,
            border4_unit_h_scaled_px=b4_uh_s,
            border4_unit_w_scaled_px=B_border4_px
        )
        
        # IMPORTANT: 设置各层的 raw 单元尺寸（供边渲染日志里的 b0/h0 以及 b0→s=B/b0）
        solution.outer_unit_w_px = outer_w_raw
        solution.outer_unit_h_px = outer_h_raw
        solution.inner_unit_w_px = inner_w_raw
        solution.inner_unit_h_px = inner_h_raw
        solution.border3_unit_w_px = b3_w_raw
        solution.border3_unit_h_px = b3_h_raw
        solution.border4_unit_w_px = b4_w_raw
        solution.border4_unit_h_px = b4_h_raw
        
        # === NEW: 为 Fixed-N 模式补齐角区避让参数与角框 ===
        # Fixed-N后处理函数已不再需要，求解器中已正确设置S值

        # 画布基准（含出血）
        L0 = solution.bleed_px
        T0 = solution.bleed_px
        R0 = solution.canvas_px - solution.bleed_px
        B0 = solution.canvas_px - solution.bleed_px

        # 外层：保持求解器中已设置的S值，不再重复修改
        S = getattr(solution, "outer_corner_side_px", 0)
        bw = getattr(solution, "outer_border_width_px", 0)
        if S > 0:
            # 计算公式验证参数
            L_effective = (R0 - solution.bleed_px) - (L0 + solution.bleed_px)  # 有效边长
            n = outer_tiles_per_edge
            B = B_outer_px
            m = S / B if B > 0 else 0
            
            # 边长校验：n·B + 2·S ?= L
            formula_left = n * B + 2 * S
            formula_check = "✔" if abs(formula_left - L_effective) < 2 else "✗"
            
            self.logger.info(f"[Fixed‑N公式] outer: n={n}, m={m:.3f}, L={L_effective}")
            self.logger.info(f"[Fixed‑N公式] 解得：B={B:.1f}, S=m·B={S:.1f}, bw={bw}")
            self.logger.info(f"[Fixed‑N公式] 使用：dx=dy=S={S} (角主导方案)")
            self.logger.info(f"[Fixed‑N公式] 边长校验：n·B + 2·S = {n}×{B:.1f} + 2×{S:.1f} = {formula_left:.1f} ?= L={L_effective} {formula_check}")

        # 内缩累计：外→内→三→四
        inset_inner = getattr(solution, "outer_border_width_px", 0)
        L1, T1, R1, B1 = L0 + inset_inner, T0 + inset_inner, R0 - inset_inner, B0 - inset_inner
        S = getattr(solution, "inner_corner_side_px", 0)
        bw = getattr(solution, "inner_border_width_px", 0)
        if S > 0:
            # 保持求解器中已设置的S值，不再重复修改
            self.logger.info(f"[Fixed‑N公式] inner: S={S}, bw={bw}, 使用dx=dy=S={S} (角主导方案)")

        inset_b3 = inset_inner + getattr(solution, "inner_border_width_px", 0)
        L2, T2, R2, B2 = L0 + inset_b3, T0 + inset_b3, R0 - inset_b3, B0 - inset_b3
        S = getattr(solution, "border3_corner_side_px", 0)
        bw = getattr(solution, "border3_width_px", 0)
        if S > 0:
            # 保持求解器中已设置的S值，不再重复修改
            self.logger.info(f"[Fixed‑N公式] border3: S={S}, bw={bw}, 使用dx=dy=S={S} (角主导方案)")

        inset_b4 = inset_b3 + getattr(solution, "border3_width_px", 0)
        L3, T3, R3, B3 = L0 + inset_b4, T0 + inset_b4, R0 - inset_b4, B0 - inset_b4
        S = getattr(solution, "border4_corner_side_px", 0)
        bw = getattr(solution, "border4_width_px", 0)
        if S > 0:
            # 保持求解器中已设置的S值，不再重复修改
            self.logger.info(f"[Fixed‑N公式] border4: S={S}, bw={bw}, 使用dx=dy=S={S} (角主导方案)")

        self.logger.info("=== Fixed-N模式求解完成 ===")
        return solution

    def _edgewise_corner_geometry(self, layout: LayoutSolution, which: str, n: int, m: float):
        """
        按边/按角独立的角花几何计算
        解决条带与角花节拍不一致问题
        
        Args:
            layout: 布局解决方案
            which: 层级 ("outer", "inner", "border3", "border4")
            n: 每条边的重复数
            m: 角花与条带关系的无量纲系数 (m = corner_w_scaled / unit_w_scaled)
        """
        if n <= 0:
            return
            
        self.logger.info(f"[按边独立] 开始计算 {which} 层级的按边独立几何")
        
        # 1) 获取基础几何参数
        canvas_px = layout.canvas_px
        L0 = layout.bleed_px
        
        # 计算该层的inset（内缩距离）
        inset = 0
        if which in ("inner", "border3", "border4"):
            inset += getattr(layout, "outer_border_width_px", 0)
        if which in ("border3", "border4"):
            inset += getattr(layout, "inner_border_width_px", 0)
        if which == "border4":
            inset += getattr(layout, "border3_width_px", 0)
            
        # 该层的可绘区域
        Lc, Tc = L0 + inset, L0 + inset
        Rc, Bc = canvas_px - L0 - inset, canvas_px - L0 - inset
        
        self.logger.info(f"[按边独立] {which} 层可绘区域: L={Lc}, T={Tc}, R={Rc}, B={Bc}")
        
        # 2) 先用统一的S作为初始估算（从现有offsets获取）
        offsets_attr = f"{which}_corner_offsets_px"
        current_offsets = getattr(layout, offsets_attr, None)
        if not current_offsets:
            self.logger.warning(f"[按边独立] {which} 层没有现有的offsets，跳过")
            return
            
        # 从现有offsets读取统一的dx/dy作为初始值
        dx_initial = current_offsets["top"]["left"]
        dy_initial = current_offsets["left"]["top"]
        
        # 3) 计算每条边的可用跨度L_edge和步长B_edge
        B_per_edge = {}
        edges = ["top", "right", "bottom", "left"]
        
        for edge in edges:
            if edge in ["top", "bottom"]:
                # 水平边：可用跨度 = 总宽度 - 左右两端的dx
                L_edge = (Rc - dx_initial) - (Lc + dx_initial)
            else:  # left, right
                # 垂直边：可用跨度 = 总高度 - 上下两端的dy
                L_edge = (Bc - dy_initial) - (Tc + dy_initial)
                
            if L_edge <= 0:
                self.logger.warning(f"[按边独立] {which}.{edge} 边可用跨度 <= 0: {L_edge}")
                B_per_edge[edge] = 0
            else:
                B_per_edge[edge] = L_edge / float(n)
                
        self.logger.info(f"[按边独立] {which} 每条边的步长B: {B_per_edge}")
        
        # 4) 计算每个角的S（使用相邻两边的最小B）
        S_per_corner = {}
        corner_edge_map = {
            "TL": ("top", "left"),
            "TR": ("top", "right"),
            "BR": ("bottom", "right"),
            "BL": ("bottom", "left")
        }
        
        for corner, (edge1, edge2) in corner_edge_map.items():
            B1 = B_per_edge.get(edge1, 0)
            B2 = B_per_edge.get(edge2, 0)
            if B1 > 0 and B2 > 0:
                # 使用两边的最小步长，确保两边都能无缝接角
                B_min = min(B1, B2)
                S_corner = int(round(m * B_min))
                
                # 新增：保证角花占地不小于条带厚度
                bw = getattr(layout, f"{which}_border_width_px", 0)
                if bw > 0 and S_corner < bw:
                    self.logger.info(f"[按边独立] {which}.{corner} S={S_corner} < bw={bw}，按厚度下限修正为 bw")
                    S_corner = int(bw)
                
                S_per_corner[corner] = S_corner
                self.logger.info(f"[按边独立] {which}.{corner}: B1={B1:.1f}, B2={B2:.1f}, B_min={B_min:.1f}, S={S_corner}")
            else:
                S_per_corner[corner] = 0
                self.logger.warning(f"[按边独立] {which}.{corner}: 边步长无效 B1={B1}, B2={B2}")
        
        # 5) 存储到layout中
        B_attr = f"{which}_B_per_edge_px"
        S_attr = f"{which}_S_per_corner_px"
        setattr(layout, B_attr, B_per_edge)
        setattr(layout, S_attr, S_per_corner)
        
        # 6) 更新offsets（每条边的两端使用相邻角的S）
        new_offsets = {}
        for edge in edges:
            if edge == "top":
                left_corner, right_corner = "TL", "TR"
            elif edge == "right":
                left_corner, right_corner = "TR", "BR"  # right边的"左端"是TR，"右端"是BR
            elif edge == "bottom":
                left_corner, right_corner = "BL", "BR"  # bottom边从左到右
            else:  # left
                left_corner, right_corner = "TL", "BL"  # left边从上到下
                
            if edge in ["top", "bottom"]:
                new_offsets[edge] = {
                    "left": S_per_corner.get(left_corner, 0),
                    "right": S_per_corner.get(right_corner, 0)
                }
            else:  # left, right
                new_offsets[edge] = {
                    "top": S_per_corner.get(left_corner, 0),
                    "bottom": S_per_corner.get(right_corner, 0)
                }
                
        setattr(layout, offsets_attr, new_offsets)
        self.logger.info(f"[按边独立] {which} 更新后的offsets: {new_offsets}")
        
        # 7) 更新corner_boxes（使用每个角自己的S）
        boxes_attr = f"{which}_corner_boxes"
        new_boxes = {}
        
        for corner, S_corner in S_per_corner.items():
            if S_corner <= 0:
                continue
                
            if corner == "TL":
                x1, y1 = Lc, Tc
                x2, y2 = x1 + S_corner, y1 + S_corner
            elif corner == "TR":
                x2, y1 = Rc, Tc
                x1, y2 = x2 - S_corner, y1 + S_corner
            elif corner == "BR":
                x2, y2 = Rc, Bc
                x1, y1 = x2 - S_corner, y2 - S_corner
            elif corner == "BL":
                x1, y2 = Lc, Bc
                x2, y1 = x1 + S_corner, y2 - S_corner
                
            new_boxes[corner] = (x1, y1, x2, y2)
            self.logger.info(f"[按边独立] {which}.{corner} 角框: ({x1}, {y1}) -> ({x2}, {y2}), 尺寸={S_corner}x{S_corner}")
            
        setattr(layout, boxes_attr, new_boxes)
        
        # 8) 更新统一的corner_side_px字段（取四角的平均值，用于兼容现有代码）
        if S_per_corner:
            avg_S = int(round(sum(S_per_corner.values()) / len(S_per_corner)))
            side_attr = f"{which}_corner_side_px"
            setattr(layout, side_attr, avg_S)
            self.logger.info(f"[按边独立] {which} 统一角花边长更新为平均值: {avg_S}")
        
        self.logger.info(f"[按边独立] {which} 层级按边独立几何计算完成")
