# 自适应头巾模板设计工具

基于智能图案分析的自适应边框系统，专为110cm×110cm头巾设计优化。

## 🚀 系统特色

- 🔍 **智能图案分析**: 自动检测条带素材的节奏单元，无需手工调整
- 📏 **自适应边框**: 根据图案特性和期望行数智能计算最优边框厚度
- 🔲 **角空白处理**: 四角自动预留15×15cm和6×6cm空白区域，动态边界控制
- 🔄 **相位连续性**: 四边使用同一素材旋转，确保拐角处图案无缝连接
- 📐 **等比例缩放**: 小元素相对64cm基准智能重映射
- 🎯 **质量评估**: 多维度评分系统选择最优布局方案

## 📊 技术规格

- **画布尺寸**: 110cm × 110cm
- **像素尺寸**: 12992 × 12992 (300 DPI)
- **无裁切原则**: 仅等比缩放，保持图案完整性
- **整数重复**: 长度方向完整显示整数个节奏单元
- **角空白**: 外边框15×15cm，内边框6×6cm，不越界保证
- **自适应厚度**: 厚度方向通过M行叠加，花型比例不失真

## 🎮 核心算法

- **PatternAnalyzer**: 相似度算法分析节奏单元
- **AdaptiveLayoutSolver**: 多参数优化求解最佳配置
- **BorderRenderer**: 四边旋转铺排与相位锁定
- **CenterLayoutManager**: 等比例缩放与网格重排

## 🛠 安装依赖

```bash
pip install -r requirements.txt
```

提示：当前界面基于 Gradio，不依赖 Flask。`requirements.txt` 已移除 Flask；`pytoshop` 为可选，仅在需要实验备用 PSD 导出方法时安装。

## 🚀 快速开始

```bash
python main_adaptive.py
```

程序将启动Web界面，通过浏览器访问即可使用。

依赖与兼容说明
- 界面：使用 Gradio。`templates/index.html` 为历史保留的 Flask 演示页，目前不参与运行。
- PSD 导出：仅 psd-tools 方法可用；pytoshop、gimp 入口为占位，当前返回未实现提示。
- 环境变量：在导入 Gradio 前设置 `GRADIO_ANALYTICS_ENABLED=False`、`GRADIO_SERVER_NAME=127.0.0.1`，并通过 `launch(..., show_api=False)` 控制 API 信息展示。

## 💡 使用方法

1. **上传条带图案** - 系统自动分析节奏单元
2. **设置期望行数** - 1行(简洁) / 2行(平衡) / 3行(丰富)
3. **调整高级参数** - 角空白、小元素、颜色等
4. **点击'分析图案'** - 查看智能分析结果和质量评分
5. **生成预览** - 快速查看效果
6. **生成高清模板** - 创建300DPI最终文件

## ⭐ 优势特性

- 🚫 **零裁切**: 绝不裁切图案，仅通过等比缩放保持完整性
- 🎯 **智能化**: 全自动参数计算，无需专业设计知识
- 🔧 **高质量**: 多维度评估确保最佳视觉效果
- ⚡ **快速**: 秒级分析，分钟级生成
- 🎨 **专业**: 符合印刷行业标准规范

## 📁 项目结构

```
adaptive_headscarf_template/
├── main_adaptive.py          # 主程序入口
├── requirements.txt          # 依赖列表
├── README.md                # 说明文档
├── src/                     # 核心源码
│   ├── adaptive_web_interface.py         # Web界面
│   ├── adaptive_headscarf_template.py    # 核心模板系统
│   ├── pattern_analyzer.py              # 图案分析器
│   ├── adaptive_layout_solver.py        # 布局求解器
│   ├── border_renderer.py               # 边框渲染器
│   └── center_layout_manager.py         # 中心布局管理器
├── configs/                 # 配置文件
├── output/                  # 输出目录
└── test_images/            # 测试图片
```

## 🔧 故障排除

如果遇到启动问题：

1. 确保Python 3.8+
2. 确保PIL/Pillow已安装
3. 确保gradio已安装
4. 检查网络连接（gradio需要下载组件）

## 📞 技术支持

遇到问题请检查：
- Python版本兼容性
- 依赖包完整性
- 网络连接状态

