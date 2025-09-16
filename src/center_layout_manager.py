"""
CenterLayoutManager - 中心区域布局管理器
支持小元素等比例切换和自适应重排
"""

from PIL import Image, ImageDraw
from typing import List, Tuple, Dict, Optional
from dataclasses import dataclass
import math

@dataclass
class GridElementConfig:
    """小元素配置"""
    element_type: str = "square"          # "square" | "circle" | "custom"
    element_pattern: Optional[str] = None # 自定义图案路径
    size_cm: float = 3.0                  # 元素尺寸(基准)
    spacing_cm: float = 12.25             # 元素间距(基准)
    top_margin_cm: float = 6.125          # 顶部边距(基准)
    row2_offset_cm: float = 6.125         # 第二行左偏移(基准)
    color: Tuple[int, int, int] = (0, 0, 0)  # 元素颜色
    enabled: bool = True
    anchor_mode: str = "relative"         # "relative" | "refit"

class CenterLayoutManager:
    """中心区域布局管理器"""
    
    def __init__(self, dpi: int = 300):
        self.dpi = dpi
        self.baseline_center_cm = 64.0  # 基准中心尺寸
    
    def cm_to_px(self, cm: float) -> int:
        """厘米转像素"""
        return int(round(cm * self.dpi / 2.54))
    
    def px_to_cm(self, px: int) -> float:
        """像素转厘米"""
        return px * 2.54 / self.dpi
    
    def calculate_center_scaling_factor(self, current_center_size_px: int) -> float:
        """
        计算中心缩放系数
        
        Args:
            current_center_size_px: 当前中心区域像素尺寸
            
        Returns:
            float: 缩放系数 k_center
        """
        current_center_cm = self.px_to_cm(current_center_size_px)
        return current_center_cm / self.baseline_center_cm
    
    def scale_grid_config(self, 
                         grid_config: GridElementConfig, 
                         scaling_factor: float) -> GridElementConfig:
        """
        按缩放系数调整网格配置
        
        Args:
            grid_config: 原始网格配置
            scaling_factor: 缩放系数
            
        Returns:
            GridElementConfig: 缩放后的配置
        """
        scaled_config = GridElementConfig(
            element_type=grid_config.element_type,
            element_pattern=grid_config.element_pattern,
            size_cm=grid_config.size_cm * scaling_factor,
            spacing_cm=grid_config.spacing_cm * scaling_factor,
            top_margin_cm=grid_config.top_margin_cm * scaling_factor,
            row2_offset_cm=grid_config.row2_offset_cm * scaling_factor,
            color=grid_config.color,
            enabled=grid_config.enabled,
            anchor_mode=grid_config.anchor_mode
        )
        
        return scaled_config
    
    def generate_grid_layout(self,
                           center_region: Tuple[int, int, int, int],
                           grid_config: GridElementConfig,
                           scaling_factor: float) -> List[Tuple[int, int]]:
        """
        生成网格布局位置
        
        Args:
            center_region: 中心区域 (x1, y1, x2, y2)
            grid_config: 网格配置
            scaling_factor: 缩放系数
            
        Returns:
            List[Tuple[int, int]]: 元素位置列表
        """
        if not grid_config.enabled:
            return []
        
        # 缩放配置
        scaled_config = self.scale_grid_config(grid_config, scaling_factor)
        
        if scaled_config.anchor_mode == "relative":
            return self._generate_relative_layout(center_region, scaled_config)
        else:  # refit
            return self._generate_refit_layout(center_region, scaled_config)
    
    def _generate_relative_layout(self,
                                center_region: Tuple[int, int, int, int],
                                scaled_config: GridElementConfig) -> List[Tuple[int, int]]:
        """
        生成相对模式布局（等比例缩放）
        
        Args:
            center_region: 中心区域
            scaled_config: 缩放后的配置
            
        Returns:
            List[Tuple[int, int]]: 元素位置列表
        """
        positions = []
        
        x1, y1, x2, y2 = center_region
        center_width = x2 - x1
        center_height = y2 - y1
        
        # 转换为像素
        element_size_px = self.cm_to_px(scaled_config.size_cm)
        spacing_px = self.cm_to_px(scaled_config.spacing_cm)
        top_margin_px = self.cm_to_px(scaled_config.top_margin_cm)
        row2_offset_px = self.cm_to_px(scaled_config.row2_offset_cm)
        
        # 计算有效区域
        effective_y1 = y1 + top_margin_px
        effective_y2 = y2 - top_margin_px
        effective_height = effective_y2 - effective_y1
        
        if effective_height < element_size_px:
            return positions
        
        # 计算行数
        max_rows = self._calculate_max_rows(effective_height, element_size_px)
        
        # 计算行间距
        if max_rows > 1:
            total_element_height = max_rows * element_size_px
            total_gap_space = effective_height - total_element_height
            row_spacing = total_gap_space / (max_rows - 1)
        else:
            row_spacing = 0
        
        # 生成位置
        current_y = effective_y1
        for row_index in range(max_rows):
            # 交替行偏移
            if row_index % 2 == 0:
                left_margin = x1
            else:
                left_margin = x1 + row2_offset_px
            
            # 每行5个元素
            for col_index in range(5):
                x = left_margin + col_index * (element_size_px + spacing_px)
                
                # 检查边界
                if x + element_size_px <= x2:
                    positions.append((x, int(current_y)))
            
            # 移动到下一行
            if row_index < max_rows - 1:
                current_y += element_size_px + row_spacing
        
        return positions
    
    def _generate_refit_layout(self,
                             center_region: Tuple[int, int, int, int],
                             scaled_config: GridElementConfig) -> List[Tuple[int, int]]:
        """
        生成重适应模式布局（保持元素尺寸，重新计算行列）
        
        Args:
            center_region: 中心区域
            scaled_config: 缩放后的配置
            
        Returns:
            List[Tuple[int, int]]: 元素位置列表
        """
        positions = []
        
        x1, y1, x2, y2 = center_region
        center_width = x2 - x1
        center_height = y2 - y1
        
        # 转换为像素
        element_size_px = self.cm_to_px(scaled_config.size_cm)
        
        # 计算边距
        margin_ratio = 0.1  # 10%边距
        margin_x = int(center_width * margin_ratio)
        margin_y = int(center_height * margin_ratio)
        
        # 有效区域
        effective_x1 = x1 + margin_x
        effective_y1 = y1 + margin_y
        effective_x2 = x2 - margin_x
        effective_y2 = y2 - margin_y
        effective_width = effective_x2 - effective_x1
        effective_height = effective_y2 - effective_y1
        
        if effective_width < element_size_px or effective_height < element_size_px:
            return positions
        
        # 计算能放置的行数和列数
        cols_fit = effective_width // element_size_px
        rows_fit = effective_height // element_size_px
        
        if cols_fit <= 0 or rows_fit <= 0:
            return positions
        
        # 计算实际间距（均匀分布）
        if cols_fit > 1:
            spacing_x = (effective_width - cols_fit * element_size_px) / (cols_fit - 1)
        else:
            spacing_x = 0
            
        if rows_fit > 1:
            spacing_y = (effective_height - rows_fit * element_size_px) / (rows_fit - 1)
        else:
            spacing_y = 0
        
        # 生成网格位置
        for row in range(rows_fit):
            for col in range(cols_fit):
                x = effective_x1 + col * (element_size_px + spacing_x)
                y = effective_y1 + row * (element_size_px + spacing_y)
                positions.append((int(x), int(y)))
        
        return positions
    
    def _calculate_max_rows(self, effective_height: int, element_size_px: int) -> int:
        """计算最大行数"""
        if effective_height < element_size_px:
            return 0
        
        # 最小行间距为元素大小的一半
        min_row_spacing = element_size_px // 2
        
        # 计算理论最大行数
        available_for_spacing = effective_height - element_size_px
        if available_for_spacing <= 0:
            return 1
            
        additional_rows = available_for_spacing // (element_size_px + min_row_spacing)
        return 1 + int(additional_rows)
    
    def render_grid_elements(self,
                           canvas: Image.Image,
                           positions: List[Tuple[int, int]],
                           grid_config: GridElementConfig,
                           scaling_factor: float) -> Image.Image:
        """
        渲染小元素
        
        Args:
            canvas: 画布
            positions: 元素位置列表
            grid_config: 网格配置
            scaling_factor: 缩放系数
            
        Returns:
            Image.Image: 渲染后的画布
        """
        if not positions or not grid_config.enabled:
            return canvas
        
        # 缩放配置
        scaled_config = self.scale_grid_config(grid_config, scaling_factor)
        element_size_px = self.cm_to_px(scaled_config.size_cm)
        
        for x, y in positions:
            canvas = self._draw_single_element(
                canvas, x, y, element_size_px, scaled_config
            )
        
        return canvas
    
    def _draw_single_element(self,
                           canvas: Image.Image,
                           x: int,
                           y: int,
                           size_px: int,
                           config: GridElementConfig) -> Image.Image:
        """
        绘制单个小元素
        
        Args:
            canvas: 画布
            x, y: 位置
            size_px: 尺寸(像素)
            config: 配置
            
        Returns:
            Image.Image: 绘制后的画布
        """
        if config.element_type == "square":
            return self._draw_square(canvas, x, y, size_px, config.color)
        elif config.element_type == "circle":
            return self._draw_circle(canvas, x, y, size_px, config.color)
        elif config.element_type == "custom" and config.element_pattern:
            return self._draw_custom_pattern(canvas, x, y, size_px, config.element_pattern)
        else:
            # 默认绘制方形
            return self._draw_square(canvas, x, y, size_px, config.color)
    
    def _draw_square(self,
                    canvas: Image.Image,
                    x: int,
                    y: int,
                    size: int,
                    color: Tuple[int, int, int]) -> Image.Image:
        """绘制方形元素"""
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([x, y, x + size, y + size], fill=color)
        return canvas
    
    def _draw_circle(self,
                    canvas: Image.Image,
                    x: int,
                    y: int,
                    size: int,
                    color: Tuple[int, int, int]) -> Image.Image:
        """绘制圆形元素"""
        draw = ImageDraw.Draw(canvas)
        draw.ellipse([x, y, x + size, y + size], fill=color)
        return canvas
    
    def _draw_custom_pattern(self,
                           canvas: Image.Image,
                           x: int,
                           y: int,
                           size: int,
                           pattern_path: str) -> Image.Image:
        """绘制自定义图案元素"""
        try:
            pattern_img = Image.open(pattern_path).convert("RGBA")
            
            # 保持长宽比缩放
            pattern_resized = self._resize_keep_aspect_ratio(pattern_img, size, size)
            
            # 计算居中位置
            paste_x = x + (size - pattern_resized.width) // 2
            paste_y = y + (size - pattern_resized.height) // 2
            
            # 粘贴图片
            if pattern_resized.mode == 'RGBA':
                canvas.paste(pattern_resized, (paste_x, paste_y), pattern_resized)
            else:
                canvas.paste(pattern_resized, (paste_x, paste_y))
            
            return canvas
            
        except Exception as e:
            print(f"[警告] 自定义图案加载失败: {e}")
            # 降级为方形
            return self._draw_square(canvas, x, y, size, (128, 128, 128))
    
    def _resize_keep_aspect_ratio(self, 
                                img: Image.Image, 
                                max_width: int, 
                                max_height: int) -> Image.Image:
        """保持长宽比缩放图片"""
        original_width, original_height = img.size
        
        # 计算缩放比例
        width_ratio = max_width / original_width
        height_ratio = max_height / original_height
        scale_ratio = min(width_ratio, height_ratio)
        
        # 计算新尺寸
        new_width = int(original_width * scale_ratio)
        new_height = int(original_height * scale_ratio)
        
        # 缩放图片
        return img.resize((new_width, new_height), Image.Resampling.LANCZOS)
    
    def generate_center_layout_info(self,
                                  center_size_px: int,
                                  grid_config: GridElementConfig) -> Dict:
        """
        生成中心布局信息（用于调试和UI显示）
        
        Args:
            center_size_px: 中心区域尺寸
            grid_config: 网格配置
            
        Returns:
            Dict: 布局信息
        """
        scaling_factor = self.calculate_center_scaling_factor(center_size_px)
        scaled_config = self.scale_grid_config(grid_config, scaling_factor)
        
        # 模拟区域计算位置数量
        mock_region = (0, 0, center_size_px, center_size_px)
        positions = self.generate_grid_layout(mock_region, grid_config, scaling_factor)
        
        return {
            'baseline_center_cm': self.baseline_center_cm,
            'current_center_cm': self.px_to_cm(center_size_px),
            'scaling_factor': scaling_factor,
            'original_element_size_cm': grid_config.size_cm,
            'scaled_element_size_cm': scaled_config.size_cm,
            'original_spacing_cm': grid_config.spacing_cm,
            'scaled_spacing_cm': scaled_config.spacing_cm,
            'element_count': len(positions),
            'anchor_mode': grid_config.anchor_mode
        }