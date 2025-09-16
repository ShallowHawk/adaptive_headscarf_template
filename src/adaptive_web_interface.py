"""自适应头巾模板系统的Gradio web界面"""

import os
import hashlib
from datetime import datetime, timezone
# 在导入 gradio 之前设置环境变量以确保生效
# Gradio 环境变量已在模块顶部设置
import gradio as gr
from PIL import Image
from typing import Optional, Tuple, Dict, Any
import tempfile
import json
import sys
from pathlib import Path

# 导入日志系统
from .logger_manager import get_module_logger, performance_monitor, log_exceptions

# 禁用Gradio分析功能，避免网络超时
os.environ['GRADIO_ANALYTICS_ENABLED'] = 'False'
os.environ['GRADIO_SERVER_NAME'] = '127.0.0.1'
# 禁用API信息生成，防止JSON schema错误


# 添加src目录到路径
src_path = Path(__file__).parent
sys.path.insert(0, str(src_path))

try:
    from .adaptive_headscarf_template import AdaptiveHeadscarfTemplate, AdaptiveTemplateConfig
    from .center_layout_manager import GridElementConfig
except ImportError:
    # 如果相对导入失败，使用绝对导入
    from adaptive_headscarf_template import AdaptiveHeadscarfTemplate, AdaptiveTemplateConfig
    from center_layout_manager import GridElementConfig

class AdaptiveHeadscarfWebInterface:
    """自适应头巾模板系统的Web界面"""
    
    @staticmethod
    def validate_and_fix_hex_color(hex_color):
        """简化的颜色验证方法 - 提高跨平台可靠性"""
        # 获取颜色调试专用logger
        from .logger_manager import get_logger_manager
        logger_manager = get_logger_manager()
        
        logger_manager.log_color_debug("color_input_v2", {
            "input": str(hex_color),
            "input_repr": repr(hex_color),
            "type": str(type(hex_color))
        })
        
        # 处理空值或无效输入
        if not hex_color or not isinstance(hex_color, (str, int, float)):
            logger_manager.log_color_debug("invalid_input", {
                "input": repr(hex_color),
                "result": "#F5F5F5",
                "reason": "空值或类型无效"
            })
            return "#F5F5F5"
        
        # 转换为字符串并清理
        hex_color = str(hex_color).strip()
        
        logger_manager.log_color_debug("color_preprocessing", {
            "original": hex_color,
            "stripped": hex_color,
            "step": "字符串预处理"
        })
        
        # 【新增】处理Gradio ColorPicker可能返回的RGB格式
        # 检查是否是rgb()或rgba()格式
        if hex_color.startswith('rgb(') or hex_color.startswith('rgba('):
            logger_manager.log_color_debug("rgb_format_detected", {
                "input": hex_color,
                "step": "检测到RGB格式"
            })
            try:
                import re
                # 【修复】提取RGB值 - 支持小数值
                rgb_match = re.search(r'rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)', hex_color)
                if rgb_match:
                    # 转换为浮点数然后四舍五入到整数
                    r = max(0, min(255, round(float(rgb_match.group(1)))))
                    g = max(0, min(255, round(float(rgb_match.group(2)))))
                    b = max(0, min(255, round(float(rgb_match.group(3)))))
                    
                    result = f"#{r:02X}{g:02X}{b:02X}"
                    logger_manager.log_color_debug("rgb_conversion_success", {
                        "input": hex_color,
                        "raw_values": [rgb_match.group(1), rgb_match.group(2), rgb_match.group(3)],
                        "rounded_values": [r, g, b],
                        "result": result
                    })
                    return result
            except Exception as e:
                logger_manager.log_color_debug("rgb_conversion_failed", {
                    "input": hex_color,
                    "error": str(e),
                    "fallback": "#F5F5F5"
                })
                return "#F5F5F5"
        
        # 移除无关字符，只保留hex相关字符
        clean_hex = ''.join(c for c in hex_color if c.isalnum() or c == '#')
        
        # 处理常见格式
        if not clean_hex.startswith('#'):
            # 处理纯hex格式（无#前缀）
            if len(clean_hex) == 6 and all(c in '0123456789ABCDEFabcdef' for c in clean_hex):
                clean_hex = '#' + clean_hex
            elif len(clean_hex) == 3 and all(c in '0123456789ABCDEFabcdef' for c in clean_hex):
                # 处理短格式 RGB -> RRGGBB
                clean_hex = '#' + ''.join(c*2 for c in clean_hex)
            else:
                logger_manager.log_color_debug("non_standard_format", {
                    "input": hex_color,
                    "cleaned": clean_hex,
                    "result": "#F5F5F5"
                })
                return "#F5F5F5"
        
        # 验证最终格式
        if len(clean_hex) != 7 or not clean_hex.startswith('#'):
            logger_manager.log_color_debug("invalid_format", {
                "input": hex_color,
                "cleaned": clean_hex,
                "result": "#F5F5F5"
            })
            return "#F5F5F5"
        
        # 验证并转换hex字符
        try:
            r = int(clean_hex[1:3], 16)
            g = int(clean_hex[3:5], 16) 
            b = int(clean_hex[5:7], 16)
            
            # 确保RGB值在有效范围内
            r = max(0, min(255, r))
            g = max(0, min(255, g))
            b = max(0, min(255, b))
            
            result = f"#{r:02X}{g:02X}{b:02X}"
            
            logger_manager.log_color_debug("validation_success_v2", {
                "input": hex_color,
                "cleaned": clean_hex,
                "rgb_values": [r, g, b],
                "result": result
            })
            
            return result
            
        except (ValueError, IndexError) as e:
            logger_manager.log_color_debug("conversion_failed", {
                "input": hex_color,
                "cleaned": clean_hex,
                "error": str(e),
                "result": "#F5F5F5"
            })
            return "#F5F5F5"
    
    def __init__(self):
        # 初始化日志系统
        self.logger = get_module_logger('web')
        self.logger.info("初始化AdaptiveHeadscarfWebInterface")
        
        # 设置默认输出目录
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.default_output_dir = os.path.join(project_root, "output")
        
        # 确保默认输出目录存在
        os.makedirs(self.default_output_dir, exist_ok=True)
        self.logger.debug(f"默认输出目录: {self.default_output_dir}")
        
        # 临时目录（改为项目根目录下，避免落到系统盘）
        temp_base = os.path.join(self.default_output_dir, "temp")
        os.makedirs(temp_base, exist_ok=True)
        # 不再使用系统临时目录，统一放在项目 output/temp 下
        self.temp_dir = temp_base
        self.logger.debug(f"临时目录: {self.temp_dir}")
        
        self.current_template = None
        self.current_config = None
        
    def create_interface(self):
        """创建并配置Gradio界面"""
        
        with gr.Blocks(title="自适应头巾模板设计工具", theme=gr.themes.Soft(), css="""
            .color-btn {
                min-width: 120px !important;
                width: 120px !important;
                height: 40px !important;
                border-radius: 8px !important;
                margin: 2px !important;
                padding: 4px 8px !important;
                font-size: 12px !important;
                font-family: monospace !important;
                font-weight: bold !important;
                position: relative !important;
                transition: all 0.2s ease !important;
                border: 2px solid rgba(0,0,0,0.2) !important;
            }
            .color-btn:hover {
                transform: scale(1.05) !important;
                box-shadow: 0 4px 12px rgba(0,0,0,0.3) !important;
            }
            """) as interface:
            gr.Markdown("""
            # 🎨 自适应头巾模板设计工具
            
            **全新智能化设计系统** - 自动分析图案节奏，智能调整边框厚度，保证四边相位连续
            
            **核心特性**: 
            - 🔍 **智能图案分析**: 自动检测节奏单元，无需手工调整
            - 📏 **自适应边框**: 根据图案和行数智能计算最优厚度
            - 🔲 **角空白处理**: 四角自动预留15×15cm和6×6cm空白区域
            - 🔄 **相位连续**: 四边拐角处图案无缝连接
            - 📐 **等比例缩放**: 中心元素智能适应不同边框尺寸
            
            **技术规格**: 110cm×110cm，300DPI，12992×12992像素
            """)
            
            with gr.Row():
                # 左侧：图案配置
                with gr.Column(scale=1):
                    gr.Markdown("### 🎨 图案配置")
                    
                    # 外边框图案 - 旧输入改为隐藏，由"分层素材卡片"联动写值
                    with gr.Group():
                        gr.Markdown("**外边框图案** - 用于四边边框的条带素材")
                        border_pattern = gr.File(
                            label="上传边框图案 (旧入口，已隐藏)",
                            file_types=[".png", ".jpg", ".jpeg"],
                            type="filepath",
                            visible=False
                        )
                        
                        # 图案分析结果显示
                        pattern_analysis = gr.Markdown("", visible=False)
                        
                        # 手动检测覆盖选项
                        with gr.Accordion("🔧 手动检测覆盖", open=False):
                            gr.Markdown("**高级用户选项** - 手动指定单元宽度和偏移（覆盖自动检测）")
                            
                            manual_override_enabled = gr.Checkbox(
                                label="启用手动覆盖", 
                                value=False,
                                info="勾选后将使用手动设置的参数，忽略自动检测结果"
                            )
                            
                            with gr.Row():
                                manual_unit_width = gr.Slider(
                                    minimum=10, maximum=500, value=100, step=1,
                                    label="手动单元宽度 (像素)",
                                    interactive=False
                                )
                                manual_x_offset = gr.Slider(
                                    minimum=0, maximum=200, value=0, step=1,
                                    label="手动X偏移 (像素)",
                                    interactive=False
                                )
                            
                            def update_manual_controls(enabled):
                                return (
                                    gr.Slider(interactive=enabled),
                                    gr.Slider(interactive=enabled)
                                )
                            
                            manual_override_enabled.change(
                                fn=update_manual_controls,
                                inputs=[manual_override_enabled],
                                outputs=[manual_unit_width, manual_x_offset]
                            )
                    
                    # 角花配置 - 新增功能
                    with gr.Group():
                        gr.Markdown("**🌸 角花配置** - 全新功能!")
                        
                        # 缩放权威选择
                        scale_authority = gr.Radio(
                            choices=[
                                ("边框权威 (推荐)", "border"),
                                ("角花权威 (角花决定缩放)", "corner")
                            ],
                            value="border",
                            label="缩放权威",
                            info="选择缩放倍率的决定权：边框权威使用现有逻辑，角花权威根据角花大小调整整体缩放"
                        )
                        
                        # 角花素材上传
                        with gr.Row():
                            # 旧角花输入改为隐藏，由"分层素材卡片"联动写值
                            outer_corner_asset = gr.File(
                                label="外角花素材 (旧入口，已隐藏)",
                                file_types=[".png", ".jpg", ".jpeg"],
                                type="filepath",
                                visible=False
                            )
                            inner_corner_asset = gr.File(
                                label="内角花素材 (旧入口，已隐藏)",
                                file_types=[".png", ".jpg", ".jpeg"],
                                type="filepath",
                                visible=False
                            )
                        
                        # 第三层和第四层角花素材上传
                        with gr.Row():
                            border3_corner_asset = gr.File(
                                label="第三层角花素材 (旧入口，已隐藏)",
                                file_types=[".png", ".jpg", ".jpeg"],
                                type="filepath",
                                visible=False
                            )
                            border4_corner_asset = gr.File(
                                label="第四层角花素材 (旧入口，已隐藏)",
                                file_types=[".png", ".jpg", ".jpeg"],
                                type="filepath",
                                visible=False
                            )
                        
                        # 角花单位数配置
                        with gr.Row():
                            outer_corner_units = gr.Slider(
                                minimum=1, maximum=5, value=1, step=1,
                                label="外角花单位数",
                                info="角花包含的边框单位数量"
                            )
                            inner_corner_units = gr.Slider(
                                minimum=1, maximum=5, value=1, step=1,
                                label="内角花单位数", 
                                info="内角花包含的边框单位数量"
                            )
                        
                        # 第三层和第四层角花单位数配置
                        with gr.Row():
                            border3_corner_units = gr.Slider(
                                minimum=1, maximum=5, value=1, step=1,
                                label="第三层角花单位数",
                                info="第三层角花包含的边框单位数量"
                            )
                            border4_corner_units = gr.Slider(
                                minimum=1, maximum=5, value=1, step=1,
                                label="第四层角花单位数", 
                                info="第四层角花包含的边框单位数量"
                            )
                        
                        # Fixed-N模式配置
                        with gr.Accordion("🎯 固定条数模式 (Fixed-N)", open=True):
                            gr.Markdown("**数量驱动模式** - 固定每边条带数量，自动反推缩放")
                            
                            # 铺排驱动模式选择
                            with gr.Row():
                                tile_count_mode = gr.Radio(
                                    choices=[
                                        ("自动模式", "auto"),
                                        ("固定条数", "fixed_n")
                                    ],
                                    value="auto",
                                    label="铺排驱动",
                                    info="自动：传统缩放模式 | 固定条数：指定每边条带数量"
                                )
                            
                            # 每边条带数量配置（仅在固定条数模式时显示）
                            with gr.Group(visible=False) as fixed_n_controls:
                                with gr.Row():
                                    outer_tiles_per_edge = gr.Slider(
                                        minimum=1, maximum=40, value=10, step=1,
                                        label="外层每边条带数 (n)",
                                        info="外边框每条边的条带单元数量"
                                    )
                                    inner_tiles_per_edge = gr.Slider(
                                        minimum=1, maximum=40, value=10, step=1,
                                        label="内层每边条带数 (n)",
                                        info="内边框每条边的条带单元数量"
                                    )
                                
                                with gr.Row():
                                    border3_tiles_per_edge = gr.Slider(
                                        minimum=1, maximum=40, value=10, step=1,
                                        label="第三层每边条带数 (n)",
                                        info="第三层边框每条边的条带单元数量"
                                    )
                                    border4_tiles_per_edge = gr.Slider(
                                        minimum=1, maximum=40, value=10, step=1,
                                        label="第四层每边条带数 (n)",
                                        info="第四层边框每条边的条带单元数量"
                                    )
                                
                                # 厚度保持选项
                                with gr.Row():
                                    preserve_thickness = gr.Checkbox(
                                        value=False,
                                        label="保持素材厚度",
                                        info="只缩放宽度（沿边方向），保持原始厚度不变 | 取消勾选：等比缩放，避免图案拉伸"
                                    )
                        
                        # 角花对齐选项
                        with gr.Row():
                            snap_to_unit = gr.Checkbox(
                                value=True,
                                label="单位对齐",
                                info="角区边长对齐到步长的整数倍，避免1px接缝"
                            )
                            rotation_strategy = gr.Radio(
                                choices=[
                                    ("旋转", "rotate"),
                                    ("镜像", "mirror")
                                ],
                                value="rotate",
                                label="方向策略",
                                info="角花的四角方向处理方式"
                            )
                        
                        # 🔧 专家方案新增参数
                        with gr.Accordion("🔧 专家参数（专业用户）", open=False):
                            gr.Markdown("**专家方案参数** - 精确控制角花与边框的匹配")
                            
                            # 单元尺寸来源
                            with gr.Row():
                                unit_size_source = gr.Radio(
                                    choices=[
                                        ("整图即单元", "whole_image"),
                                        ("手动指定", "manual")
                                    ],
                                    value="whole_image",
                                    label="单元尺寸来源",
                                    info="整图：边框图片整体作为一个单元 | 手动：指定具体的单元尺寸"
                                )
                            
                            # 手动单元参数（当选择manual时显示）
                            with gr.Row(visible=False) as manual_unit_row:
                                manual_unit_w_raw = gr.Number(
                                    value=100,
                                    label="手动单元宽度 (px)",
                                    info="原始素材中一个重复单元的宽度"
                                )
                                manual_unit_h_raw = gr.Number(
                                    value=None,
                                    label="手动单元高度 (px，可选)",
                                    info="留空则使用图片高度"
                                )
                            
                            # 用户微调缩放因子
                            with gr.Row():
                                user_scale_factor = gr.Slider(
                                    minimum=0.8, maximum=1.2, value=1.0, step=0.05,
                                    label="用户缩放因子",
                                    info="在边框权威模式下的微调倍率（1.0=标准，1.1=+10%）"
                                )
                            
                            # 角花臂长配置
                            with gr.Row():
                                corner_arm_tiles_x = gr.Slider(
                                    minimum=1, maximum=5, value=1, step=1,
                                    label="角花水平臂长（边框单位数）",
                                    info="角花L形水平臂占用的边框单位数量"
                                )
                                corner_arm_tiles_y = gr.Slider(
                                    minimum=1, maximum=5, value=1, step=1,
                                    label="角花垂直臂长（边框单位数）",
                                    info="角花L形垂直臂占用的边框单位数量"
                                )
                            
                            # 显示控制
                            with gr.Row():
                                show_corners = gr.Checkbox(
                                    value=True,
                                    label="显示角花",
                                    info="是否渲染角花元素"
                                )
                                fill_corner_blanks = gr.Checkbox(
                                    value=False,
                                    label="填充角空白",
                                    info="是否填充角花区域的空白部分"
                                )
                            
                            # 内边框统一缩放控制（专家修正2）
                            with gr.Row():
                                unified_inner_outer_scale = gr.Checkbox(
                                    value=False,
                                    label="锁定内外统一倍率",
                                    info="关闭=内外边框各自精准适配厚度；开启=使用相同缩放因子保证视觉统一"
                                )
                            
                            # 单元尺寸来源变化时控制手动参数的显示
                            def update_manual_unit_visibility(source):
                                return gr.Row(visible=(source == "manual"))
                            
                            unit_size_source.change(
                                fn=update_manual_unit_visibility,
                                inputs=[unit_size_source],
                                outputs=[manual_unit_row]
                            )

                    # 边框铺排模式
                    with gr.Group():
                        gr.Markdown("**边框铺排模式**")
                        
                        tile_mode = gr.Radio(
                            choices=[
                                ("直排 (Butt-join) - 推荐", "straight"),
                                ("相位连续 (高级)", "phase_continuous")
                            ],
                            value="straight",
                            label="铺排模式",
                            info="直排：四边仅旋转，不裁切，适合大多数素材；相位连续：四边镜像+相位调整，适合特殊需求"
                        )
                        
                        fill_mode = gr.Radio(
                            choices=[
                                ("完整单元 (Whole Units) - 推荐", "whole_units"),
                                ("裁切填充 (Crop)", "crop")
                            ],
                            value="whole_units",
                            label="填充模式",
                            info="完整单元：只铺完整的图案单元，避免截断；裁切填充：可能裁切图案来填满边框"
                        )
                        
                        border_align = gr.Radio(
                            choices=[
                                ("居中 (Center) - 推荐", "center"),
                                ("起始位置 (Start)", "start"),
                                ("结束位置 (End)", "end")
                            ],
                            value="center",
                            label="对齐方式",
                            info="当使用完整单元模式时，如何对齐剩余空间"
                        )
                    
                    # 自适应参数
                    with gr.Group():
                        gr.Markdown("**自适应参数**")
                        
                        desired_rows = gr.Slider(
                            minimum=1, maximum=3, value=1, step=1,
                            label="期望边框行数 - 系统将自动计算最优厚度"
                        )
                        
                        # 新增：缩放模式选择
                        scale_mode = gr.Radio(
                            choices=[
                                ("自动优化缩放", "auto"),
                                ("手动控制缩放", "manual")
                            ],
                            value="auto",
                            label="缩放模式",
                            info="自动：系统优化布局 | 手动：直接控制元素大小"
                        )
                        
                        # 自动模式参数
                        with gr.Row(visible=True) as auto_scale_row:
                            scale_min = gr.Slider(
                                minimum=0.1, maximum=1.0, value=0.5, step=0.05,
                                label="最小缩放比例",
                                info="0.1=缩小到10% | 0.5=缩小到50% | 1.0=原始大小"
                            )
                            scale_max = gr.Slider(
                                minimum=1.0, maximum=5.0, value=2.0, step=0.05,
                                label="最大缩放比例",
                                info="1.0=原始大小 | 2.0=放大2倍 | 5.0=放大5倍"
                            )
                        
                        # 缩放预设按钮
                        with gr.Row():
                            gr.Markdown("**快速预设：**")
                            preset_tiny = gr.Button("迷你 (0.3-0.5)", size="sm")
                            preset_small = gr.Button("小 (0.5-1.0)", size="sm")
                            preset_normal = gr.Button("标准 (0.8-1.25)", size="sm")
                            preset_large = gr.Button("大 (1.5-3.0)", size="sm")
                            preset_huge = gr.Button("巨大 (2.0-5.0)", size="sm")
                        
                        # 手动模式参数
                        with gr.Column(visible=False) as manual_scale_col:
                            manual_scale = gr.Slider(
                                minimum=0.3, maximum=2.0, value=1.0, step=0.01,
                                label="缩放因子",
                                info="调整元素大小：<1.0缩小 | 1.0原始 | >1.0放大"
                            )
                            scale_preview = gr.Markdown("**预估效果**: 加载中...")
                    
                    # 可选图案
                    with gr.Group():
                        gr.Markdown("**可选图案填充**")
                        
                        # 旧输入隐藏，由"分层素材卡片"联动写值
                        inner_border_pattern = gr.File(
                            label="内边框图案 (旧入口，已隐藏)",
                            file_types=[".png", ".jpg", ".jpeg"],
                            type="filepath",
                            visible=False
                        )
                        
                        border3_pattern = gr.File(
                            label="第三层边框图案 (旧入口，已隐藏)",
                            file_types=[".png", ".jpg", ".jpeg"],
                            type="filepath",
                            visible=False
                        )
                        
                        border4_pattern = gr.File(
                            label="第四层边框图案 (旧入口，已隐藏)",
                            file_types=[".png", ".jpg", ".jpeg"],
                            type="filepath",
                            visible=False
                        )

            # === 新增：分层素材上传（合并上传，一层一层） ===
            with gr.Group():
                gr.Markdown("### 📦 分层素材上传（合并上传 & 即时预览）")

                def _img_preview(path):
                    try:
                        return Image.open(path) if path else None
                    except Exception:
                        return None

                # ---- 外边框卡片 ----
                with gr.Group():
                    gr.Markdown("**外层边框**（角花 + 条带）")
                    with gr.Row():
                        with gr.Column():
                            outer_layer_corner = gr.File(label="外层角花素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            outer_corner_preview = gr.Image(
                                label="外层角花预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                        with gr.Column():
                            outer_layer_strip = gr.File(label="外层条带素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            outer_strip_preview = gr.Image(
                                label="外层条带预览",
                                type="pil", 
                                height=120,
                                visible=False
                            )
                    outer_scale_mul = gr.Slider(minimum=0.3, maximum=3.0, value=1.0, step=0.01,
                                               label="外层缩放倍数（阶段A：仅导出配置，不改变现有生成）")
                    
                    # 外层边框行数控制
                    outer_border_rows = gr.Slider(
                        minimum=1, maximum=3, value=1, step=1,
                        label="外边框行数", 
                        info="控制外边框图案的垂直层数"
                    )

                # ---- 内边框卡片 ----
                with gr.Group():
                    gr.Markdown("**内层边框**（角花 + 条带）")
                    with gr.Row():
                        with gr.Column():
                            inner_layer_corner = gr.File(label="内层角花素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            inner_corner_preview = gr.Image(
                                label="内层角花预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                        with gr.Column():
                            inner_layer_strip = gr.File(label="内层条带素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            inner_strip_preview = gr.Image(
                                label="内层条带预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                    inner_scale_mul = gr.Slider(minimum=0.3, maximum=3.0, value=1.0, step=0.01,
                                               label="内层缩放倍数（阶段A：仅导出配置）")
                    
                    # 内层边框控制
                    inner_border_width = gr.Slider(
                        minimum=2, maximum=15, value=6, step=0.5,
                        label="内边框宽度 (cm)",
                        info="内边框的宽度，影响中心区域大小"
                    )
                    inner_border_rows = gr.Slider(
                        minimum=1, maximum=3, value=1, step=1,
                        label="内边框行数",
                        info="控制内边框图案的垂直层数"  
                    )
                    gap_outer_inner = gr.Slider(
                        minimum=0.0, maximum=5.0, value=0.0, step=0.1,
                        label="外层 ↔ 内层 间距 (cm)"
                    )

                # ---- 第三层卡片 ----
                with gr.Group():
                    gr.Markdown("**第三层边框**（角花 + 条带）")
                    with gr.Row():
                        with gr.Column():
                            border3_layer_corner = gr.File(label="第三层角花素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            border3_corner_preview = gr.Image(
                                label="第三层角花预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                        with gr.Column():
                            border3_layer_strip = gr.File(label="第三层条带素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            border3_strip_preview = gr.Image(
                                label="第三层条带预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                    border3_scale_mul = gr.Slider(minimum=0.3, maximum=3.0, value=1.0, step=0.01,
                                                 label="第三层缩放倍数（阶段A：仅导出配置）")
                    
                    # 第三层边框控制
                    border3_width = gr.Slider(
                        minimum=2, maximum=15, value=6, step=0.5,
                        label="第三层边框宽度 (cm)",
                        info="第三层边框的宽度"
                    )
                    border3_rows = gr.Slider(
                        minimum=1, maximum=3, value=1, step=1,
                        label="第三层边框行数"
                    )
                    gap_inner_3 = gr.Slider(
                        minimum=0.0, maximum=5.0, value=0.0, step=0.1,
                        label="内层 ↔ 第三层 间距 (cm)"
                    )

                # ---- 第四层卡片 ----
                with gr.Group():
                    gr.Markdown("**第四层边框**（角花 + 条带）")
                    with gr.Row():
                        with gr.Column():
                            border4_layer_corner = gr.File(label="第四层角花素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            border4_corner_preview = gr.Image(
                                label="第四层角花预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                        with gr.Column():
                            border4_layer_strip = gr.File(label="第四层条带素材", file_types=[".png",".jpg",".jpeg"], type="filepath")
                            border4_strip_preview = gr.Image(
                                label="第四层条带预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                    border4_scale_mul = gr.Slider(minimum=0.3, maximum=3.0, value=1.0, step=0.01,
                                                 label="第四层缩放倍数（阶段A：仅导出配置）")
                    
                    # 第四层边框控制
                    border4_width = gr.Slider(
                        minimum=2, maximum=15, value=6, step=0.5,
                        label="第四层边框宽度 (cm)",
                        info="第四层边框的宽度"
                    )
                    border4_rows = gr.Slider(
                        minimum=1, maximum=3, value=1, step=1, 
                        label="第四层边框行数"
                    )
                    gap_3_4 = gr.Slider(
                        minimum=0.0, maximum=5.0, value=0.0, step=0.1,
                        label="第三层 ↔ 第四层 间距 (cm)"
                    )

                # —— 辅助函数：显示图片预览 ——
                def show_image_preview(file_path):
                    """显示上传图片的预览"""
                    if file_path:
                        try:
                            from PIL import Image
                            img = Image.open(file_path)
                            return gr.update(visible=True, value=img)
                        except Exception as e:
                            return gr.update(visible=False, value=None)
                    return gr.update(visible=False, value=None)
                
                def sync_and_preview(file_path):
                    """同步文件到旧输入并返回预览更新"""
                    preview_update = show_image_preview(file_path)
                    return file_path, preview_update

                # —— 事件绑定：把新卡片文件同步到旧输入并显示预览 ——
                outer_layer_strip.change(
                    fn=sync_and_preview,
                    inputs=[outer_layer_strip],
                    outputs=[border_pattern, outer_strip_preview]
                )
                outer_layer_corner.change(
                    fn=sync_and_preview,
                    inputs=[outer_layer_corner],
                    outputs=[outer_corner_asset, outer_corner_preview]
                )

                inner_layer_strip.change(
                    fn=sync_and_preview,
                    inputs=[inner_layer_strip],
                    outputs=[inner_border_pattern, inner_strip_preview]
                )
                inner_layer_corner.change(
                    fn=sync_and_preview,
                    inputs=[inner_layer_corner],
                    outputs=[inner_corner_asset, inner_corner_preview]
                )

                border3_layer_strip.change(
                    fn=sync_and_preview,
                    inputs=[border3_layer_strip],
                    outputs=[border3_pattern, border3_strip_preview]
                )
                border3_layer_corner.change(
                    fn=sync_and_preview,
                    inputs=[border3_layer_corner],
                    outputs=[border3_corner_asset, border3_corner_preview]
                )

                border4_layer_strip.change(
                    fn=sync_and_preview,
                    inputs=[border4_layer_strip],
                    outputs=[border4_pattern, border4_strip_preview]
                )
                border4_layer_corner.change(
                    fn=sync_and_preview,
                    inputs=[border4_layer_corner],
                    outputs=[border4_corner_asset, border4_corner_preview]
                )
                
                # ---- 小元素与底纹卡片 ----
                with gr.Group():
                    gr.Markdown("**小元素与底纹**")
                    
                    # 顶部控件
                    grid_enabled = gr.Checkbox(
                        label="启用小元素",
                        value=True
                    )
                    
                    # 小元素与底纹一行两列布局
                    with gr.Row():
                        # 左列：小元素
                        with gr.Column():
                            gr.Markdown("**小元素设置**")
                            grid_custom_pattern = gr.File(
                                label="上传小元素图案",
                                file_types=[".png", ".jpg", ".jpeg"],
                                type="filepath",
                                visible=True
                            )
                            grid_preview = gr.Image(
                                label="小元素预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                            
                            # 小元素参数设置
                            with gr.Row():
                                grid_size = gr.Slider(
                                    minimum=1.0, maximum=6.0, value=3.0, step=0.1,
                                    label="元素尺寸 (cm)"
                                )
                                grid_spacing = gr.Slider(
                                    minimum=6.0, maximum=20.0, value=12.0, step=0.5,
                                    label="元素间距 (cm)"
                                )
                            
                            grid_anchor_mode = gr.Dropdown(
                                choices=[
                                    ("等比例缩放", "relative"),
                                    ("自适应重排", "refit")
                                ],
                                value="relative",
                                label="布局模式"
                            )
                        
                        # 右列：背景底纹
                        with gr.Column():
                            gr.Markdown("**背景底纹设置**")
                            background_pattern = gr.File(
                                label="底纹 (可选)",
                                file_types=[".png", ".jpg", ".jpeg"],
                                type="filepath"
                            )
                            background_preview = gr.Image(
                                label="底纹预览",
                                type="pil",
                                height=120,
                                visible=False
                            )
                            
                            background_color = gr.ColorPicker(
                                label="背景颜色",
                                value="#F5F5F5"
                            )
                    
                    # 隐藏的下拉框
                    grid_type = gr.Dropdown(
                        choices=[
                            ("自定义图案", "custom")
                        ],
                        value="custom",
                        label="元素类型",
                        visible=False  # 隐藏，因为只有一个选项
                    )
                    
                    # 小元素预览事件绑定
                    grid_custom_pattern.change(
                        fn=show_image_preview,
                        inputs=[grid_custom_pattern],
                        outputs=[grid_preview]
                    )
                    
                    # 背景图案预览事件绑定
                    background_pattern.change(
                        fn=show_image_preview,
                        inputs=[background_pattern],
                        outputs=[background_preview]
                    )
                
                # 右侧：高级设置和控制
                with gr.Column(scale=1):
                    gr.Markdown("### ⚙️ 高级设置")
                    
                    # 角空白设置
                    with gr.Group():
                        gr.Markdown("**角空白设置**")
                        
                        auto_corner_blanks = gr.Checkbox(
                            label="自动角留白",
                            value=True,
                            info="勾选后系统将根据几何约束自动计算最优角留白尺寸"
                        )
                        
                        outer_corner = gr.Slider(
                            minimum=10, maximum=25, value=15, step=1,
                            label="外角空白上限 (cm) - 仅在手动模式生效",
                            interactive=False
                        )
                        inner_corner = gr.Slider(
                            minimum=4, maximum=12, value=6, step=1,
                            label="内角空白上限 (cm) - 仅在手动模式生效",
                            interactive=False
                        )
                        
                        def update_corner_controls(auto_enabled):
                            return (
                                gr.Slider(interactive=not auto_enabled),
                                gr.Slider(interactive=not auto_enabled)
                            )
                        
                        auto_corner_blanks.change(
                            fn=update_corner_controls,
                            inputs=[auto_corner_blanks],
                            outputs=[outer_corner, inner_corner]
                        )
                    
                    
                    # 边框瓦片模式设置
                    with gr.Group():
                        gr.Markdown("**边框瓦片模式**")
                        
                        inner_tile_mode = gr.Radio(
                            choices=[
                                ("直排 (Straight) - 推荐", "straight"),
                                ("相位连续 (Phase Continuous)", "phase_continuous")
                            ],
                            value="straight",
                            label="内边框瓦片模式"
                        )
                        
                        border3_tile_mode = gr.Radio(
                            choices=[
                                ("直排 (Straight) - 推荐", "straight"),
                                ("相位连续 (Phase Continuous)", "phase_continuous")
                            ],
                            value="straight",
                            label="第三层边框瓦片模式"
                        )
                        
                        border4_tile_mode = gr.Radio(
                            choices=[
                                ("直排 (Straight) - 推荐", "straight"),
                                ("相位连续 (Phase Continuous)", "phase_continuous")
                            ],
                            value="straight",
                            label="第四层边框瓦片模式"
                        )
                    
                    
            
            # 分析和预览区域
            with gr.Row():
                with gr.Column():
                    gr.Markdown("### 🔍 智能分析")
                    
                    with gr.Row():
                        analyze_btn = gr.Button("分析图案", variant="secondary")
                        preview_btn = gr.Button("生成预览", variant="secondary")
                        generate_btn = gr.Button("生成高清模板", variant="primary")
                    
                    # 分析结果显示
                    analysis_results = gr.JSON(
                        label="分析结果",
                        visible=False
                    )
                    
                    # 布局解决方案显示
                    layout_solution = gr.Markdown("", visible=False)
            
            # 预览和输出区域
            with gr.Row():
                with gr.Column():
                    gr.Markdown("### 📸 预览")
                    preview_image = gr.Image(
                        label="模板预览",
                        type="pil",
                        height=500
                    )
                
                with gr.Column():
                    gr.Markdown("### 💾 输出设置")
                    
                    with gr.Group():
                        output_filename = gr.Textbox(
                            label="文件名 (不含扩展名)",
                            value="adaptive_template",
                            placeholder="adaptive_template"
                        )
                        
                        with gr.Row():
                            output_directory = gr.Textbox(
                                label="输出目录 (留空使用默认)",
                                placeholder="留空使用 output/ 目录",
                                value="",
                                scale=4
                            )
                            browse_folder_btn = gr.Button("📁 浏览文件夹", scale=1, size="sm")
                    
                    # 状态信息
                    status_message = gr.Markdown("")
                    
                    # 下载区域
                    with gr.Group():
                        gr.Markdown("**下载文件**")
                        
                        with gr.Row():
                            download_png_btn = gr.Button("下载PNG", size="sm")
                            download_psd_btn = gr.Button("下载PSD", size="sm")
                            download_config_btn = gr.Button("下载配置", size="sm")
                        
                        download_file = gr.File(
                            label="下载文件",
                            visible=True
                        )
            
            # 事件绑定
            def update_grid_pattern_visibility(grid_type_val):
                return gr.File(visible=(grid_type_val == "custom"))
            
            grid_type.change(
                fn=update_grid_pattern_visibility,
                inputs=[grid_type],
                outputs=[grid_custom_pattern]
            )
            
            # 铺排驱动模式切换（控制Fixed-N相关控件的显示）
            def toggle_tile_count_mode(mode):
                return gr.Group(visible=(mode == "fixed_n"))
            
            tile_count_mode.change(
                fn=toggle_tile_count_mode,
                inputs=[tile_count_mode],
                outputs=[fixed_n_controls]
            )
            
            # 缩放模式切换
            def toggle_scale_mode(mode):
                auto_visible = (mode == "auto")
                manual_visible = (mode == "manual")
                return (
                    gr.Row(visible=auto_visible),  # auto_scale_row
                    gr.Column(visible=manual_visible),  # manual_scale_col
                )

            scale_mode.change(
                fn=toggle_scale_mode,
                inputs=[scale_mode],
                outputs=[auto_scale_row, manual_scale_col]
            )

            # 手动缩放预览更新
            def update_scale_preview(scale_factor, border_pattern):
                if not border_pattern:
                    return "**预估效果**: 请先上传边框图案"
                try:
                    from PIL import Image
                    img = Image.open(border_pattern)
                    unit_width = img.width
                    # 假设可用长度约3800像素（110cm - 边距）
                    available_length = 3800  
                    estimated_count = int(available_length / (unit_width * scale_factor))
                    scaled_width_cm = (unit_width * scale_factor * 2.54) / 300  # 转换为厘米
                    return f"""**预估效果**:
- 元素缩放后宽度: {scaled_width_cm:.1f} cm
- 每边预计数量: {estimated_count} 个
- 元素总数: {estimated_count * 4} 个"""
                except:
                    return "**预估效果**: 计算中..."

            manual_scale.change(
                fn=update_scale_preview,
                inputs=[manual_scale, border_pattern],
                outputs=[scale_preview]
            )
            
            # 文件夹浏览功能 - 使用更安全的实现
            def browse_folder():
                """安全的文件夹浏览功能"""
                try:
                    # 在非主线程中使用tkinter可能会有问题，所以我们提供一个安全的替代方案
                    import threading
                    import queue
                    
                    result_queue = queue.Queue()
                    
                    def open_dialog():
                        try:
                            import tkinter as tk
                            from tkinter import filedialog
                            
                            # 在新线程中创建tkinter对话框
                            root = tk.Tk()
                            root.withdraw()
                            root.lift()
                            root.attributes('-topmost', True)
                            
                            folder_path = filedialog.askdirectory(
                                title="选择输出目录",
                                initialdir=self.default_output_dir
                            )
                            
                            result_queue.put(folder_path or "")
                            root.destroy()
                            
                        except Exception as e:
                            print(f"Dialog error: {e}")
                            result_queue.put("")
                    
                    # 在单独线程中运行对话框
                    dialog_thread = threading.Thread(target=open_dialog, daemon=True)
                    dialog_thread.start()
                    dialog_thread.join(timeout=30)  # 30秒超时
                    
                    if result_queue.empty():
                        return ""
                    
                    return result_queue.get()
                    
                except Exception as e:
                    print(f"Folder browser error: {e}")
                    # 如果浏览器失败，返回默认提示
                    return ""
            
            # 更安全的事件绑定
            try:
                browse_folder_btn.click(
                    fn=browse_folder,
                    outputs=[output_directory]
                )
            except Exception as e:
                print(f"Warning: Could not set up folder browser: {e}")
                # 如果设置失败，将按钮设为不可用
                browse_folder_btn.interactive = False
            
            # 预设颜色数据 (包含用户截图中显示的颜色)
            self.preset_colors = [
                "#8A3D3D",  # RGB(138, 61, 61) - 深红棕色
                "#F5F5F5"   # RGB(245, 245, 245) - 浅灰色  
            ]
            self.delete_mode = False  # 删除模式状态
            
            
            
            
            
            
            
            
            
            
            # 预设缩放按钮事件绑定
            preset_tiny.click(lambda: (0.3, 0.5), outputs=[scale_min, scale_max])
            preset_small.click(lambda: (0.5, 1.0), outputs=[scale_min, scale_max])
            preset_normal.click(lambda: (0.8, 1.25), outputs=[scale_min, scale_max])
            preset_large.click(lambda: (1.5, 3.0), outputs=[scale_min, scale_max])
            preset_huge.click(lambda: (2.0, 5.0), outputs=[scale_min, scale_max])
            
            
            
            
            # 【颜色调试】添加ColorPicker变化事件来调试颜色传递
            def debug_color_change(color_value):
                """调试ColorPicker颜色变化"""
                from .logger_manager import get_logger_manager
                logger_manager = get_logger_manager()
                logger_manager.log_color_debug("colorpicker_change_event", {
                    "colorpicker_value": color_value,
                    "value_type": str(type(color_value)),
                    "value_repr": repr(color_value),
                    "step": "ColorPicker change事件触发"
                })
                self.logger.info(f"ColorPicker颜色变化: {repr(color_value)} (类型: {type(color_value)})")
                return color_value  # 不改变值，只记录日志
            
            background_color.change(
                fn=debug_color_change,
                inputs=[background_color],
                outputs=[]
            )
            
            # 图案上传后自动分析
            border_pattern.change(
                fn=self.auto_analyze_pattern,
                inputs=[border_pattern],
                outputs=[pattern_analysis, status_message]
            )
            
            analyze_btn.click(
                fn=self.analyze_pattern,
                inputs=[
                    border_pattern, desired_rows, scale_min, scale_max,
                    outer_corner, inner_corner
                ],
                outputs=[analysis_results, layout_solution, status_message]
            )
            
            preview_btn.click(
                fn=self.generate_preview,
                inputs=[
                    border_pattern, inner_border_pattern, background_pattern,
                    border3_pattern, border4_pattern,
                    desired_rows, scale_min, scale_max, outer_corner, inner_corner,
                    inner_border_width, border3_width, border4_width,
                    inner_tile_mode, border3_tile_mode, border4_tile_mode,
                    grid_enabled, grid_type, grid_custom_pattern, grid_anchor_mode,
                    grid_size, grid_spacing, background_color, auto_corner_blanks,
                    manual_override_enabled, manual_unit_width, manual_x_offset,
                    tile_mode, fill_mode, border_align, scale_mode, manual_scale,
                    outer_border_rows, inner_border_rows, border3_rows, border4_rows,
                    # 新增角花参数
                    scale_authority, outer_corner_asset, inner_corner_asset,
                    border3_corner_asset, border4_corner_asset,
                    outer_corner_units, inner_corner_units,
                    border3_corner_units, border4_corner_units,
                    snap_to_unit, rotation_strategy,
                    # 专家方案新增参数
                    unit_size_source, manual_unit_w_raw, manual_unit_h_raw,
                    user_scale_factor, corner_arm_tiles_x, corner_arm_tiles_y,
                    show_corners, fill_corner_blanks, unified_inner_outer_scale,
                    # Fixed-N模式参数
                    tile_count_mode, outer_tiles_per_edge, inner_tiles_per_edge,
                    border3_tiles_per_edge, border4_tiles_per_edge, preserve_thickness
                ],
                outputs=[preview_image, status_message]
            )
            
            generate_btn.click(
                fn=self.generate_template,
                inputs=[
                    border_pattern, inner_border_pattern, background_pattern,
                    border3_pattern, border4_pattern,
                    desired_rows, scale_min, scale_max, outer_corner, inner_corner,
                    inner_border_width, border3_width, border4_width,
                    inner_tile_mode, border3_tile_mode, border4_tile_mode,
                    grid_enabled, grid_type, grid_custom_pattern, grid_anchor_mode,
                    grid_size, grid_spacing, background_color,
                    manual_override_enabled, manual_unit_width, manual_x_offset,
                    tile_mode, fill_mode, border_align, output_filename, output_directory,
                    auto_corner_blanks, scale_mode, manual_scale,
                    outer_border_rows, inner_border_rows, border3_rows, border4_rows,
                    # 新增角花参数
                    scale_authority, outer_corner_asset, inner_corner_asset,
                    border3_corner_asset, border4_corner_asset,
                    outer_corner_units, inner_corner_units, 
                    border3_corner_units, border4_corner_units,
                    snap_to_unit, rotation_strategy,
                    # 专家方案新增参数
                    unit_size_source, manual_unit_w_raw, manual_unit_h_raw,
                    user_scale_factor, corner_arm_tiles_x, corner_arm_tiles_y,
                    show_corners, fill_corner_blanks, unified_inner_outer_scale,
                    # Fixed-N模式参数
                    tile_count_mode, outer_tiles_per_edge, inner_tiles_per_edge,
                    border3_tiles_per_edge, border4_tiles_per_edge, preserve_thickness
                ],
                outputs=[status_message]
            )
            
            download_png_btn.click(
                fn=self.download_png,
                outputs=[download_file, status_message]
            )
            
            download_psd_btn.click(
                fn=self.download_psd,
                outputs=[download_file, status_message]
            )
            
            download_config_btn.click(
                fn=self.download_config,
                inputs=[
                    desired_rows, scale_min, scale_max, outer_corner, inner_corner,
                    grid_enabled, grid_type, grid_anchor_mode, grid_size, grid_spacing, background_color,
                    # 新增：导出每层缩放与层间距
                    outer_scale_mul, inner_scale_mul, border3_scale_mul, border4_scale_mul,
                    gap_outer_inner, gap_inner_3, gap_3_4
                ],
                outputs=[download_file, status_message]
            )
        
        return interface
    
    def auto_analyze_pattern(self, pattern_file):
        """自动分析上传的图案"""
        if not pattern_file:
            return gr.Markdown("", visible=False), ""
        
        try:
            try:
                from .pattern_analyzer import PatternAnalyzer
            except ImportError:
                from pattern_analyzer import PatternAnalyzer
            analyzer = PatternAnalyzer()
            
            # 分析图案
            unit_box = analyzer.analyze_strip_pattern(pattern_file)
            
            analysis_text = f"""
            **📊 图案分析完成**
            - 节奏单元尺寸: {unit_box.width} × {unit_box.height} 像素
            - 起始偏移: {unit_box.x_offset} 像素
            - 素材尺寸: {unit_box.image_width} × {unit_box.image_height} 像素
            """
            
            return gr.Markdown(analysis_text, visible=True), "[成功] 图案自动分析完成"
            
        except Exception as e:
            return gr.Markdown(f"**❌ 分析失败**: {str(e)}", visible=True), f"[错误] 图案分析失败: {str(e)}"
    
    def analyze_pattern(self, pattern_file, desired_rows, scale_min, scale_max, 
                       outer_corner, inner_corner):
        """完整的图案分析和布局求解"""
        if not pattern_file:
            return {}, "", "[错误] 请先上传边框图案"
        
        try:
            # 创建配置
            config = self.create_config(
                pattern_file, None, None, None, None, desired_rows, (scale_min, scale_max),
                outer_corner, inner_corner, 6, 6, 6, "straight", "straight", "straight",
                True, "custom", None, "relative", 3.0, 12.0, "#F5F5F5", 
                False, 100, 0, "straight", "whole_units", "center", True, "auto", None,
                1, 1, 1, 1  # 默认边框行数
            )
            
            # 创建模板并分析
            template = AdaptiveHeadscarfTemplate(config)
            info = template.get_template_info()
            
            if 'error' in info:
                return {}, "", f"[错误] 分析失败: {info['error']}"
            
            # 格式化布局解决方案显示
            solution = info['layout_solution']
            layout_text = f"""
            ### 🎯 布局解决方案 (质量分数: {solution['quality_score']:.3f})
            
            - **缩放因子**: {solution['scale_factor']:.3f}
            - **实际行数**: {solution['row_count']} 行
            - **重复数量**: {solution['repeat_count']} 个单元
            - **边框厚度**: {solution['outer_border_width_cm']:.1f} cm
            - **中心区域**: {solution['center_size_cm']:.1f} cm
            """
            
            if solution['warnings']:
                layout_text += "\n**⚠️ 警告**:\n"
                for warning in solution['warnings']:
                    layout_text += f"- {warning}\n"
            
            self.current_template = template
            
            return info, layout_text, "[成功] 智能分析完成"
            
        except Exception as e:
            import traceback
            traceback.print_exc()
            return {}, "", f"[错误] 分析失败: {str(e)}"
    
    def create_config(self, border_pattern, inner_pattern, bg_pattern,
                     border3_pattern, border4_pattern,
                     desired_rows, scale_range, outer_corner, inner_corner,
                     inner_border_width, border3_width, border4_width,
                     inner_tile_mode, border3_tile_mode, border4_tile_mode,
                     grid_enabled, grid_type, grid_custom, grid_anchor_mode,
                     grid_size, grid_spacing, bg_color,
                     manual_override_enabled, manual_unit_width, manual_x_offset,
                     tile_mode, fill_mode="whole_units", border_align="center",
                     auto_corner_blanks=True,
                     scale_mode="auto", manual_scale=None,
                     outer_border_rows=1, inner_border_rows=1, 
                     border3_rows=1, border4_rows=1,
                     # 新增角花参数
                     scale_authority="border", outer_corner_asset=None, inner_corner_asset=None,
                     border3_corner_asset=None, border4_corner_asset=None,
                     outer_corner_units=1, inner_corner_units=1,
                     border3_corner_units=1, border4_corner_units=1,
                     snap_to_unit=True, rotation_strategy="rotate",
                     # 新增Fixed-N模式参数
                     tile_count_mode="auto", outer_tiles_per_edge=10, inner_tiles_per_edge=10,
                     border3_tiles_per_edge=10, border4_tiles_per_edge=10,
                     preserve_thickness=True):
        """创建自适应模板配置"""
        
        def hex_to_rgb(hex_color):
            # 使用统一的颜色验证方法
            validated_color = AdaptiveHeadscarfWebInterface.validate_and_fix_hex_color(hex_color)
            # 移除#符号进行转换
            hex_color = validated_color.lstrip('#')
            return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
        
        # 转换颜色 - 验证并修复颜色格式
        from .logger_manager import get_logger_manager
        logger_manager = get_logger_manager()
        logger_manager.log_color_debug("config_color_input", {
            "original_input": bg_color
        })
        
        # 详细的颜色处理链路日志
        logger_manager.log_color_debug("config_creation_start", {
            "raw_bg_color": bg_color,
            "bg_color_type": str(type(bg_color)),
            "bg_color_repr": repr(bg_color),
            "bg_color_str": str(bg_color),
            "step": "开始配置创建"
        })
        
        # 额外的诊断：检查是否是白色
        is_likely_white = str(bg_color).upper() in ['#FFFFFF', '#FFF', 'FFFFFF', 'FFF', 'WHITE', 'rgb(255,255,255)', 'rgba(255,255,255,1)']
        logger_manager.log_color_debug("white_color_detection", {
            "bg_color": bg_color,
            "is_likely_white": is_likely_white,
            "step": "白色检测"
        })
        
        bg_color_validated = AdaptiveHeadscarfWebInterface.validate_and_fix_hex_color(bg_color)
        logger_manager.log_color_debug("config_hex_validated", {
            "input": bg_color,
            "validated": bg_color_validated,
            "step": "hex颜色验证完成"
        })
        
        bg_rgb = hex_to_rgb(bg_color_validated)
        logger_manager.log_color_debug("config_rgb_converted", {
            "hex_input": bg_color_validated,
            "rgb_output": bg_rgb,
            "step": "RGB转换完成"
        })
        
        logger_manager.log_color_debug("config_color_final", {
            "original_input": bg_color,
            "validated_hex": bg_color_validated,
            "final_rgb": bg_rgb,
            "step": "颜色处理链路完成"
        })
        
        # 使用验证后的颜色值
        bg_color = bg_color_validated
        
        grid_rgb = (128, 128, 128)  # Default gray color for elements
        
        # 创建网格配置
        grid_config = GridElementConfig(
            element_type=grid_type,
            element_pattern=grid_custom if grid_type == "custom" else None,
            size_cm=grid_size,
            spacing_cm=grid_spacing,
            top_margin_cm=6.125,  # 使用标准值
            row2_offset_cm=6.125,  # 使用标准值
            color=grid_rgb,
            enabled=grid_enabled,
            anchor_mode=grid_anchor_mode
        )
        
        # 自动角留白：当启用时使用极大上限让求解器自由决定
        if auto_corner_blanks:
            outer_corner = 999  # 极大上限，让求解器自适应
            inner_corner = 999
        
        # 创建自适应配置
        self.logger.info(f"[Config] 创建配置 - tile_count_mode={tile_count_mode}")
        config = AdaptiveTemplateConfig(
            canvas_size_cm=110,
            bleed_width_cm=2,
            dpi=300,
            desired_rows=desired_rows,
            scale_range=scale_range,
            outer_corner_blank_cm=outer_corner,
            inner_corner_blank_cm=inner_corner,
            inner_border_mode="fixed_cm",
            inner_border_width_cm=inner_border_width,
            border3_width_cm=border3_width,
            border4_width_cm=border4_width,
            min_center_cm=50,
            grid_baseline_cm=64,
            border_pattern_path=border_pattern,
            inner_border_pattern_path=inner_pattern,
            border3_pattern_path=border3_pattern,
            border4_pattern_path=border4_pattern,
            background_pattern_path=bg_pattern,
            grid_elements=grid_config,
            background_color=bg_rgb,
            manual_override_enabled=manual_override_enabled,
            manual_unit_width=int(manual_unit_width) if manual_override_enabled else None,
            manual_x_offset=int(manual_x_offset) if manual_override_enabled else None,
            outer_tile_mode=tile_mode,
            inner_tile_mode=inner_tile_mode,
            border3_tile_mode=border3_tile_mode,
            border4_tile_mode=border4_tile_mode,
            border_fill_mode=fill_mode,
            border_align=border_align,
            scale_mode=scale_mode,  # 新增
            manual_scale_factor=manual_scale if scale_mode == "manual" else None,  # 新增
            outer_border_rows=outer_border_rows,  # 新增边框行数
            inner_border_rows=inner_border_rows,
            border3_rows=border3_rows,
            border4_rows=border4_rows,
            # 新增角花配置
            scale_authority=scale_authority,
            outer_corner_asset_path=outer_corner_asset,
            inner_corner_asset_path=inner_corner_asset,
            border3_corner_asset_path=border3_corner_asset,
            border4_corner_asset_path=border4_corner_asset,
            outer_corner_units_hint=outer_corner_units,
            inner_corner_units_hint=inner_corner_units,
            border3_corner_units_hint=border3_corner_units,
            border4_corner_units_hint=border4_corner_units,
            snap_to_unit=snap_to_unit,
            rotation_strategy=rotation_strategy,
            # 新增：整数拼接与容错（先提供默认值，后续可在UI暴露控件）
            integer_join=False,
            border_overlap_px=0,
            corner_trim_alpha=True,
            # 新增：Fixed-N模式配置
            tile_count_mode=tile_count_mode,
            outer_tiles_per_edge=outer_tiles_per_edge,
            inner_tiles_per_edge=inner_tiles_per_edge,
            border3_tiles_per_edge=border3_tiles_per_edge,
            border4_tiles_per_edge=border4_tiles_per_edge,
            preserve_thickness=preserve_thickness
        )
        
        return config
    
    def _create_anti_moire_preview(self, image: Image.Image, target_size: int) -> Image.Image:
        """
        使用金字塔下采样创建防摩尔纹预览图
        
        Args:
            image: 原始高分辨率图像
            target_size: 目标预览尺寸
            
        Returns:
            Image.Image: 防摩尔纹预览图
        """
        try:
            # 获取原始尺寸
            original_width, original_height = image.size
            original_size = max(original_width, original_height)
            
            # 如果原始图像已经很小，直接返回
            if original_size <= target_size * 2:
                image.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)
                return image
            
            # 计算下采样步骤数
            scale_ratio = original_size / target_size
            # 使用对数计算需要的下采样步骤（每步约缩小50%，即2倍关系）
            import math
            steps = max(1, int(math.log2(scale_ratio)))
            
            # 金字塔下采样：每步缩小约50%
            current_image = image
            for step in range(steps):
                current_width, current_height = current_image.size
                current_size = max(current_width, current_height)
                
                # 计算下一级的尺寸（至少保持目标尺寸的2倍以上）
                next_size = max(target_size * 2, current_size // 2)
                
                if next_size >= current_size * 0.9:  # 如果缩放比例太小，跳出循环
                    break
                
                # 等比例缩放到下一级
                scale_factor = next_size / current_size
                new_width = int(current_width * scale_factor)
                new_height = int(current_height * scale_factor)
                
                # 使用高质量重采样
                current_image = current_image.resize(
                    (new_width, new_height), 
                    Image.Resampling.LANCZOS
                )
            
            # 最终缩放到目标尺寸
            current_image.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)
            
            return current_image
            
        except Exception as e:
            # 如果金字塔下采样失败，回退到标准方法
            print(f"[警告] 金字塔下采样失败，使用标准缩放: {e}")
            image.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)
            return image
    
    def generate_preview(self, border_pattern, inner_pattern, bg_pattern,
                        border3_pattern, border4_pattern,
                        desired_rows, scale_min, scale_max, outer_corner, inner_corner,
                        inner_border_width, border3_width, border4_width,
                        inner_tile_mode, border3_tile_mode, border4_tile_mode,
                        grid_enabled, grid_type, grid_custom, grid_anchor_mode,
                        grid_size, grid_spacing, bg_color, auto_corner_blanks,
                        manual_override_enabled, manual_unit_width, manual_x_offset,
                        tile_mode, fill_mode, border_align, scale_mode, manual_scale,
                        outer_border_rows, inner_border_rows, border3_rows, border4_rows,
                        # 新增角花参数
                        scale_authority, outer_corner_asset, inner_corner_asset,
                        border3_corner_asset, border4_corner_asset,
                        outer_corner_units, inner_corner_units, 
                        border3_corner_units, border4_corner_units,
                        snap_to_unit, rotation_strategy,
                        # 专家方案新增参数
                        unit_size_source, manual_unit_w_raw, manual_unit_h_raw,
                        user_scale_factor, corner_arm_tiles_x, corner_arm_tiles_y,
                        show_corners, fill_corner_blanks, unified_inner_outer_scale,
                        # Fixed-N模式参数
                        tile_count_mode, outer_tiles_per_edge, inner_tiles_per_edge,
                        border3_tiles_per_edge, border4_tiles_per_edge, preserve_thickness):
        """生成预览图 - 修复版：一次求解，支持DPI覆盖"""
        if not border_pattern:
            return None, "[错误] 请先上传边框图案"
        
        # 【颜色调试】记录接收到的原始bg_color值
        from .logger_manager import get_logger_manager
        logger_manager = get_logger_manager()
        logger_manager.log_color_debug("preview_function_entry", {
            "raw_bg_color": bg_color,
            "bg_color_type": str(type(bg_color)),
            "bg_color_repr": repr(bg_color),
            "step": "generate_preview函数入口"
        })
        
        # 额外日志：记录所有颜色相关参数
        self.logger.info(f"生成预览 - 接收到的背景颜色参数: {repr(bg_color)} (类型: {type(bg_color)})")
        
        try:
            # 【关键修复9】创建高DPI配置进行求解，确保分析和求解在300DPI下进行
            config = self.create_config(
                border_pattern, inner_pattern, bg_pattern, border3_pattern, border4_pattern,
                desired_rows, (scale_min, scale_max), outer_corner, inner_corner,
                inner_border_width, border3_width, border4_width,
                inner_tile_mode, border3_tile_mode, border4_tile_mode,
                grid_enabled, grid_type, grid_custom, grid_anchor_mode,
                grid_size, grid_spacing, bg_color,
                manual_override_enabled, manual_unit_width, manual_x_offset,
                tile_mode, fill_mode, border_align, auto_corner_blanks=auto_corner_blanks,
                scale_mode=scale_mode, manual_scale=manual_scale,
                outer_border_rows=outer_border_rows, inner_border_rows=inner_border_rows,
                border3_rows=border3_rows, border4_rows=border4_rows,
                # 新增角花参数
                scale_authority=scale_authority, outer_corner_asset=outer_corner_asset,
                inner_corner_asset=inner_corner_asset, 
                border3_corner_asset=border3_corner_asset, border4_corner_asset=border4_corner_asset,
                outer_corner_units=outer_corner_units, inner_corner_units=inner_corner_units,
                border3_corner_units=border3_corner_units, border4_corner_units=border4_corner_units,
                snap_to_unit=snap_to_unit, rotation_strategy=rotation_strategy,
                # Fixed-N模式参数
                tile_count_mode=tile_count_mode,
                outer_tiles_per_edge=int(outer_tiles_per_edge),
                inner_tiles_per_edge=int(inner_tiles_per_edge),
                border3_tiles_per_edge=int(border3_tiles_per_edge),
                border4_tiles_per_edge=int(border4_tiles_per_edge),
                preserve_thickness=bool(preserve_thickness)
            )
            
            # 使用标准300DPI进行分析和求解
            config.dpi = 300
            
            # 【关键修复10】创建模板并完成分析+求解（仅一次）
            template = AdaptiveHeadscarfTemplate(config)
            
            # 预热：完成图案分析和布局求解
            layout_solution = template.solve_layout()  # 确保求解完成
            
            # 【关键修复11】使用DPI覆盖生成预览（使用150DPI渲染，但布局保持300DPI的结果）
            temp_path = os.path.join(self.temp_dir, "preview.png")
            self.logger.info(f"开始生成预览模板: temp_path={temp_path}, dpi_override=150")
            self.logger.info(f"背景颜色配置: {template.config.background_color}")
            
            canvas = template.generate_template(temp_path, dpi_override=150)
            self.logger.info(f"预览模板生成完成: 画布尺寸={canvas.size}, 模式={canvas.mode}")
            
            # 使用金字塔下采样避免摩尔纹
            preview_size = 600
            self.logger.info(f"开始防摩尔纹处理: 原始尺寸={canvas.size}, 目标尺寸={preview_size}x{preview_size}")
            canvas = self._create_anti_moire_preview(canvas, preview_size)
            self.logger.info(f"防摩尔纹处理完成: 最终尺寸={canvas.size}")
            
            # 【关键修复12】保存模板实例和参数，供高清生成复用
            self.current_config = config
            self.current_template = template  # 重要：保存已分析+求解的模板
            
            # 缓存当前参数用于一致性检查
            self._last_preview_params = (border_pattern, inner_pattern, bg_pattern, desired_rows, 
                                       scale_min, scale_max, outer_corner, inner_corner,
                                       manual_override_enabled, manual_unit_width, manual_x_offset,
                                       tile_mode, fill_mode, border_align, auto_corner_blanks,
                                       scale_mode, manual_scale, outer_border_rows, inner_border_rows,
                                       border3_rows, border4_rows)
            
            print(f"[Debug] 预览生成完成，布局解决方案已缓存，可用于高清生成复用")
            
            return canvas, "[成功] 预览生成完成"
            
        except Exception as e:
            import traceback
            traceback.print_exc()
            return None, f"[错误] 预览生成失败: {str(e)}"
    
    def generate_template(self, border_pattern, inner_pattern, bg_pattern,
                         border3_pattern, border4_pattern,
                         desired_rows, scale_min, scale_max, outer_corner, inner_corner,
                         inner_border_width, border3_width, border4_width,
                         inner_tile_mode, border3_tile_mode, border4_tile_mode,
                         grid_enabled, grid_type, grid_custom, grid_anchor_mode,
                         grid_size, grid_spacing, bg_color,
                         manual_override_enabled, manual_unit_width, manual_x_offset,
                         tile_mode, fill_mode, border_align, output_filename, output_directory,
                         auto_corner_blanks=True, scale_mode="auto", manual_scale=None,
                         outer_border_rows=1, inner_border_rows=1, border3_rows=1, border4_rows=1,
                         # 新增角花参数
                         scale_authority="border", outer_corner_asset=None, inner_corner_asset=None,
                         border3_corner_asset=None, border4_corner_asset=None,
                         outer_corner_units=1, inner_corner_units=1,
                         border3_corner_units=1, border4_corner_units=1,
                         snap_to_unit=True, rotation_strategy="rotate",
                         # 专家方案新增参数
                         unit_size_source="whole_image", manual_unit_w_raw=None, manual_unit_h_raw=None,
                         user_scale_factor=1.0, corner_arm_tiles_x=1, corner_arm_tiles_y=1,
                         show_corners=True, fill_corner_blanks=False, unified_inner_outer_scale=False,
                         # Fixed-N模式参数
                         tile_count_mode="auto", outer_tiles_per_edge=10, inner_tiles_per_edge=10,
                         border3_tiles_per_edge=10, border4_tiles_per_edge=10, preserve_thickness=True):
        """生成高分辨率模板 - 修复版：复用预览的布局解决方案"""
        if not border_pattern:
            return "[错误] 请先上传边框图案"
        
        try:
            # 确定输出路径
            if output_directory and output_directory.strip():
                output_dir = output_directory.strip()
                os.makedirs(output_dir, exist_ok=True)
            else:
                output_dir = self.default_output_dir
            
            # 确定文件名（时间戳 + 短哈希，避免覆盖且可追溯）
            base_name = (output_filename.strip() if (output_filename and output_filename.strip()) else "adaptive_template")
            # 统一批次时间戳（UTC）
            ts = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%SZ')
            try:
                # 以关键参数构造短哈希，确保相同参数得到相同前缀
                key_data = {
                    "border_pattern": border_pattern,
                    "inner_pattern": inner_pattern,
                    "bg_pattern": bg_pattern,
                    "border3_pattern": border3_pattern,
                    "border4_pattern": border4_pattern,
                    "desired_rows": desired_rows,
                    "scale_min": scale_min,
                    "scale_max": scale_max,
                    "outer_corner": outer_corner,
                    "inner_corner": inner_corner,
                    "manual_override_enabled": bool(manual_override_enabled),
                    "manual_unit_width": int(manual_unit_width) if manual_override_enabled else None,
                    "manual_x_offset": int(manual_x_offset) if manual_override_enabled else None,
                    "tile_mode": tile_mode,
                    "fill_mode": fill_mode,
                    "border_align": border_align,
                    "auto_corner_blanks": bool(auto_corner_blanks),
                    "scale_mode": scale_mode,
                    "manual_scale": manual_scale,
                    "outer_border_rows": int(outer_border_rows),
                    "inner_border_rows": int(inner_border_rows),
                    "border3_rows": int(border3_rows),
                    "border4_rows": int(border4_rows),
                }
                key_json = json.dumps(key_data, ensure_ascii=False, sort_keys=True, default=str)
                short_hash = hashlib.sha1(key_json.encode('utf-8')).hexdigest()[:8]
            except Exception:
                short_hash = "unknown"

            run_stem = f"{base_name}_{ts}_{short_hash}"
            output_path = os.path.join(output_dir, f"{run_stem}.png")
            
            # 【关键修复13】检查是否可以复用预览的模板实例
            current_params = (border_pattern, inner_pattern, bg_pattern, desired_rows, 
                            scale_min, scale_max, outer_corner, inner_corner,
                            manual_override_enabled, manual_unit_width, manual_x_offset,
                            tile_mode, fill_mode, border_align, auto_corner_blanks,
                            scale_mode, manual_scale, outer_border_rows, inner_border_rows,
                            border3_rows, border4_rows)
            
            # 如果有缓存的模板且参数一致，复用布局解决方案
            if (self.current_template is not None and 
                hasattr(self, '_last_preview_params') and 
                self._last_preview_params == current_params):
                
                print(f"[Debug] 复用预览模板的布局解决方案，确保预览与高清一致")
                template = self.current_template
                
                # 直接使用300DPI生成高清版本（无DPI覆盖，使用原始300DPI）
                canvas = template.generate_template(output_path)
                
            else:
                print(f"[Debug] 未找到匹配的缓存模板，重新创建（这会导致与预览不一致）")
                
                # 创建新模板（回退方案，但会导致不一致）
                config = self.create_config(
                    border_pattern, inner_pattern, bg_pattern, border3_pattern, border4_pattern,
                    desired_rows, (scale_min, scale_max), outer_corner, inner_corner,
                    inner_border_width, border3_width, border4_width,
                    inner_tile_mode, border3_tile_mode, border4_tile_mode,
                    grid_enabled, grid_type, grid_custom, grid_anchor_mode,
                    grid_size, grid_spacing, bg_color,
                    manual_override_enabled, manual_unit_width, manual_x_offset,
                    tile_mode, fill_mode, border_align, auto_corner_blanks,
                    scale_mode, manual_scale, outer_border_rows, inner_border_rows,
                    border3_rows, border4_rows,
                    # 新增角花参数
                    scale_authority=scale_authority, outer_corner_asset=outer_corner_asset,
                    inner_corner_asset=inner_corner_asset, 
                    border3_corner_asset=border3_corner_asset, border4_corner_asset=border4_corner_asset,
                    outer_corner_units=outer_corner_units, inner_corner_units=inner_corner_units,
                    border3_corner_units=border3_corner_units, border4_corner_units=border4_corner_units,
                    snap_to_unit=snap_to_unit, rotation_strategy=rotation_strategy,
                    # Fixed-N模式参数
                    tile_count_mode=tile_count_mode,
                    outer_tiles_per_edge=int(outer_tiles_per_edge),
                    inner_tiles_per_edge=int(inner_tiles_per_edge),
                    border3_tiles_per_edge=int(border3_tiles_per_edge),
                    border4_tiles_per_edge=int(border4_tiles_per_edge),
                    preserve_thickness=bool(preserve_thickness)
                )
                
                config.dpi = 300  # 高分辨率
                template = AdaptiveHeadscarfTemplate(config)
                canvas = template.generate_template(output_path)
            
            # 保存路径和配置（记录本次批次主干，供PSD命名共用）
            self.output_path = output_path
            self.current_config = template.config
            self.current_template = template
            
            # 获取解决方案信息
            layout_solution = template.solve_layout()
            
            return f"""[成功] 高分辨率自适应模板已生成！

**文件信息**:
- 路径: {output_path}
- 尺寸: {canvas.width}×{canvas.height} 像素 (110cm×110cm @ 300DPI)

**布局方案**:
- 缩放因子: {layout_solution.scale_factor:.3f}
- 实际行数: {layout_solution.row_count}
- 边框厚度: {template.layout_solver.px_to_cm(layout_solution.outer_border_width_px):.1f}cm
- 中心区域: {template.layout_solver.px_to_cm(layout_solution.center_size_px):.1f}cm
- 质量分数: {layout_solution.quality_score:.3f}"""
            
        except Exception as e:
            import traceback
            traceback.print_exc()
            return f"[错误] 模板生成失败: {str(e)}"
    
    def download_png(self):
        """下载PNG文件"""
        try:
            if not hasattr(self, 'output_path') or not os.path.exists(self.output_path):
                return None, "[错误] 没有可下载的模板，请先生成高清模板"
            
            return self.output_path, "[成功] PNG下载就绪"
            
        except Exception as e:
            return None, f"[错误] 下载失败: {str(e)}"
    
    def download_psd(self):
        """下载PSD文件（增强错误诊断版本）"""
        import os
        import psutil
        
        try:
            if not self.current_template:
                self.logger.error("PSD导出失败: 当前模板为空")
                return None, "[错误] 没有可下载的模板，请先分析图案并生成预览"
            
            # 生成PSD文件路径：与最近一次PNG同批次同主干（若有），否则使用时间戳+短哈希
            if hasattr(self, 'output_path') and self.output_path and os.path.exists(os.path.dirname(self.output_path)):
                base_no_ext = os.path.splitext(self.output_path)[0]
                psd_path = base_no_ext + ".psd"
            else:
                ts = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%SZ')
                short_hash = 'unknown'
                try:
                    import dataclasses
                    cfg = getattr(self, 'current_config', None)
                    if cfg is not None and dataclasses.is_dataclass(cfg):
                        from dataclasses import asdict
                        key_json = json.dumps(asdict(cfg), ensure_ascii=False, sort_keys=True, default=str)
                        short_hash = hashlib.sha1(key_json.encode('utf-8')).hexdigest()[:8]
                except Exception:
                    pass
                run_stem = f"adaptive_template_{ts}_{short_hash}"
                psd_path = os.path.join(self.default_output_dir, f"{run_stem}.psd")
            self.logger.info(f"开始PSD导出: 路径={psd_path}")
            
            # 系统信息诊断
            process = psutil.Process(os.getpid())
            memory_info = process.memory_info()
            memory_mb = memory_info.rss / 1024 / 1024
            self.logger.info(f"PSD导出前系统状态: 内存使用={memory_mb:.1f}MB, 进程PID={os.getpid()}")
            
            # 模板配置诊断
            config = self.current_template.config
            self.logger.info(f"模板配置: DPI={config.dpi}, 画布={config.canvas_size_cm}cm, 背景色={config.background_color}")
            
            # 【关键修复】强制使用300 DPI导出PSD，确保正确的像素尺寸和物理尺寸
            self.logger.info("开始PSD导出（300DPI）...")
            self.current_template.export_psd(psd_path, dpi_override=300)
            self.logger.info("PSD导出完成")
            
            # 验证导出结果
            if os.path.exists(psd_path):
                file_size_mb = os.path.getsize(psd_path) / (1024 * 1024)
                self.logger.info(f"PSD文件导出成功: 大小={file_size_mb:.2f}MB")
                return psd_path, f"[成功] PSD文件下载就绪 ({file_size_mb:.1f}MB @ 300 DPI) - 包含分层结构，可在Photoshop中编辑"
            else:
                self.logger.error("PSD导出失败: 文件未创建")
                return None, "[错误] PSD导出失败: 文件未创建"
            
        except MemoryError as e:
            self.logger.error(f"PSD导出内存不足: {str(e)}")
            return None, f"[错误] PSD导出失败 - 内存不足: 需要更多可用内存来处理12992x12992像素的高分辨率图像。建议：1) 关闭其他程序释放内存 2) 重启程序清理内存碎片"
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            self.logger.error(f"PSD导出异常: {str(e)}")
            self.logger.error(f"详细错误信息:\n{error_details}")
            
            # 提供更详细的错误信息
            error_msg = f"[错误] PSD导出失败: {str(e)}"
            if "Unable to allocate" in str(e):
                error_msg += "\n\n💡 这是内存不足错误，建议：\n• 关闭其他占用内存的程序\n• 重启应用程序清理内存\n• 确保系统有至少2GB可用内存"
            elif "psd-tools" in str(e):
                error_msg += "\n\n💡 这是PSD库错误，建议：\n• 检查psd-tools库是否正确安装\n• 尝试重新安装依赖包"
            
            return None, error_msg
    
    def download_config(self, desired_rows, scale_min, scale_max, outer_corner, inner_corner,
                       grid_enabled, grid_type, grid_anchor_mode, grid_size, grid_spacing,
                       bg_color,
                       # 新增：阶段A导出的每层缩放与层间距
                       outer_scale_mul, inner_scale_mul, border3_scale_mul, border4_scale_mul,
                       gap_outer_inner, gap_inner_3, gap_3_4):
        """下载配置文件"""
        try:
            def hex_to_rgb(hex_color):
                # 使用统一的颜色验证方法
                validated_color = AdaptiveHeadscarfWebInterface.validate_and_fix_hex_color(hex_color)
                # 安全转换hex到RGB
                try:
                    r = int(validated_color[1:3], 16)
                    g = int(validated_color[3:5], 16)
                    b = int(validated_color[5:7], 16)
                    return (r, g, b)
                except Exception as e:
                    # 转换失败时使用默认浅灰色
                    from .logger_manager import get_logger_manager
                    logger_manager = get_logger_manager()
                    logger_manager.log_color_debug("hex_to_rgb_fallback", {
                        "input": hex_color,
                        "validated": validated_color,
                        "error": str(e),
                        "fallback": (245, 245, 245)
                    })
                    return (245, 245, 245)
            
            # 创建配置字典（阶段A：扩展导出字段 layer_scale_multipliers / inter_border_gaps_cm）
            config_data = {
                "canvas_size_cm": 110,
                "desired_rows": desired_rows,
                "scale_range": [scale_min, scale_max],
                "outer_corner_blank_cm": outer_corner,
                "inner_corner_blank_cm": inner_corner,
                "background_color": list(hex_to_rgb(bg_color)),
                "grid_elements": {
                    "element_type": grid_type,
                    "size_cm": grid_size,
                    "spacing_cm": grid_spacing,
                    "color": [128, 128, 128],  # Default gray color
                    "enabled": grid_enabled,
                    "anchor_mode": grid_anchor_mode
                },
                "layer_scale_multipliers": {
                    "outer": float(outer_scale_mul),
                    "inner": float(inner_scale_mul),
                    "border3": float(border3_scale_mul),
                    "border4": float(border4_scale_mul)
                },
                "inter_border_gaps_cm": {
                    "outer_inner": float(gap_outer_inner),
                    "inner_3": float(gap_inner_3),
                    "3_4": float(gap_3_4)
                }
            }
            
            # 保存配置文件
            config_path = os.path.join(self.temp_dir, "adaptive_config.json")
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)
            
            return config_path, "[成功] 配置文件下载就绪"
            
        except Exception as e:
            return None, f"[错误] 配置文件生成失败: {str(e)}"

def launch_adaptive_interface(port=7860, share=False):
    """启动自适应头巾模板设计工具Web界面"""
    app = None
    try:
        interface = AdaptiveHeadscarfWebInterface()
        app = interface.create_interface()
        
        print("启动Web界面...")
        
        # 启动界面时禁用API info生成
        if port == 0:
            app.launch(share=share, inbrowser=True, show_api=False)
        else:
            app.launch(server_port=port, share=share, inbrowser=True, show_api=False)
    except Exception as e:
        print(f"启动失败: {str(e)}")
        # 尝试简化启动
        if app is not None:
            try:
                app.launch(server_port=port if port != 0 else 7860, share=share, show_api=False, quiet=True)
            except Exception as e2:
                print(f"简化启动也失败: {str(e2)}")
                raise
        else:
            print("无法创建应用界面")
            raise
