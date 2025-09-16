"""
UnitSizeProvider - 单元尺寸提供器（专家方案）
简化的素材尺寸获取，支持整图模式和手动模式
"""

from PIL import Image
from typing import Tuple, Optional, List, Literal
from dataclasses import dataclass

@dataclass
class UnitBox:
    """节奏单元框"""
    width: int        # u - 节奏单元宽
    height: int       # h - 节奏单元高
    x_offset: int     # x0 - 左起点
    image_width: int  # w0 - 素材净宽度
    image_height: int # h0 - 素材净高度
    confidence: float = 0.0  # 检测置信度 (0-1)
    candidates: List[int] = None  # 候选周期列表
    method: str = "auto"  # 检测方法: auto/fallback/manual

class UnitSizeProvider:
    """单元尺寸提供器 - 专家方案的简化实现"""
    
    def __init__(self):
        pass

    def get_unit_size(self, img_path: str, source: Literal["whole_image", "manual"] = "whole_image",
                     manual_unit_w_raw: Optional[int] = None, 
                     manual_unit_h_raw: Optional[int] = None) -> Tuple[int, int]:
        """
        获取单元尺寸 - 专家方案简化版
        
        Args:
            img_path: 图片路径
            source: "whole_image" | "manual"
            manual_unit_w_raw: 手动指定的单元宽度
            manual_unit_h_raw: 手动指定的单元高度（可选）
            
        Returns:
            Tuple[int, int]: (unit_w_raw, unit_h_raw)
        """
        if source == "whole_image":
            # 整图即单元模式
            img = Image.open(img_path)
            return img.size  # 返回 (width, height)
        else:  # manual
            # 手动指定模式
            if manual_unit_w_raw is None:
                raise ValueError("manual模式必须指定manual_unit_w_raw")
            
            # 如果没有指定高度，读取图片高度
            if manual_unit_h_raw is None:
                img = Image.open(img_path)
                unit_h = img.size[1]
            else:
                unit_h = manual_unit_h_raw
                
            return (manual_unit_w_raw, unit_h)

    def analyze_strip_pattern(self, image_path: str, manual_unit_width: Optional[int] = None) -> UnitBox:
        """
        兼容性方法 - 为了保持向后兼容
        
        Args:
            image_path: 条带素材路径
            manual_unit_width: 手动指定的单元宽度，为None时使用整图模式
            
        Returns:
            UnitBox: 节奏单元框信息
        """
        # 使用新的简化逻辑
        try:
            if manual_unit_width is not None:
                # 手动模式
                unit_w_raw, unit_h_raw = self.get_unit_size(
                    image_path, "manual", manual_unit_width, None
                )
                method = "manual_override"
                confidence = 0.95
            else:
                # 整图模式
                unit_w_raw, unit_h_raw = self.get_unit_size(image_path, "whole_image")
                method = "whole_image"
                confidence = 1.0
            
            return UnitBox(
                width=unit_w_raw,
                height=unit_h_raw,
                x_offset=0,  # 简化为0
                image_width=unit_w_raw,
                image_height=unit_h_raw,
                confidence=confidence,
                candidates=[],
                method=method
            )
            
        except Exception as e:
            print(f"[警告] 获取单元尺寸失败: {e}")
            # 安全回退
            img = Image.open(image_path)
            w, h = img.size
            return UnitBox(
                width=w,
                height=h,
                x_offset=0,
                image_width=w,
                image_height=h,
                confidence=0.5,
                candidates=[],
                method="emergency_fallback"
            )

    def get_pattern_info(self, image_path: str) -> dict:
        """
        获取图案的详细信息（简化版）
        
        Args:
            image_path: 图案路径
            
        Returns:
            dict: 图案信息
        """
        unit_box = self.analyze_strip_pattern(image_path)
        
        return {
            'unit_box': unit_box,
            'repeat_count': 1,  # 简化为1
            'coverage_ratio': 1.0,  # 简化为完全覆盖
            'effective_width': unit_box.width,
            'analysis_success': True,
            'confidence': unit_box.confidence,
            'confidence_level': "高",
            'detection_method': unit_box.method,
            'method_description': '整图即单元（专家方案简化模式）',
            'candidate_periods': [],
            'has_alternatives': False,
            'recommendation': "使用整图作为单元，配合专家方案的边框权威缩放"
        }

# 为了保持向后兼容，创建别名
PatternAnalyzer = UnitSizeProvider