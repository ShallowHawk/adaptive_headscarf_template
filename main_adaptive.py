#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自适应头巾模板设计工具
基于智能图案分析的自适应边框系统
"""

import sys
import os
import io

# 设置标准输出编码为UTF-8，解决Windows控制台编码问题
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
except AttributeError:
    pass

# Add src directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from src.adaptive_web_interface import launch_adaptive_interface

if __name__ == "__main__":
    print("🎨 自适应头巾模板设计工具")
    print("正在启动服务...")
    
    try:
        # 启动Web界面
        launch_adaptive_interface(port=0, share=False)
    except KeyboardInterrupt:
        print("\n程序已退出")
    except ImportError as e:
        print(f"\n[错误] 依赖缺失: {e}")
        print("请安装依赖: pip install gradio")
        print("完整安装: pip install -r requirements.txt")
    except Exception as e:
        print(f"\n[错误] 启动失败: {e}")
        print("请检查依赖安装: pip install -r requirements.txt")
        print("\n故障排除:")
        print("1. 确保Python 3.8+")
        print("2. 确保PIL/Pillow已安装") 
        print("3. 确保gradio已安装")
        print("4. 检查网络连接（gradio需要下载组件）")