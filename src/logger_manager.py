#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志管理器模块
提供标准化的日志管理功能，支持开发调试和生产环境
"""

import logging
import logging.config
import logging.handlers
import os
import sys
import yaml
import traceback
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
import threading
import time
from functools import wraps
import psutil

class LoggerManager:
    """日志管理器 - 统一管理所有日志功能"""
    
    _instance = None
    _lock = threading.Lock()
    _initialized = False
    
    def __new__(cls):
        """单例模式确保全局唯一"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(LoggerManager, cls).__new__(cls)
        return cls._instance
    
    def __init__(self):
        """初始化日志管理器"""
        if not self._initialized:
            self.project_root = Path(__file__).parent.parent
            self.logs_dir = self.project_root / "logs"
            self.config_dir = self.project_root / "configs"
            self.config_file = self.config_dir / "logging_config.yaml"
            
            # 确保日志目录存在
            self.logs_dir.mkdir(exist_ok=True)
            
            # 性能监控数据
            self.performance_data = {}
            self.start_times = {}
            
            # 初始化日志系统
            self._setup_logging()
            LoggerManager._initialized = True
    
    def _setup_logging(self):
        """设置日志系统"""
        try:
            # 检查配置文件是否存在
            if not self.config_file.exists():
                self._create_default_config()
            
            # 加载YAML配置
            with open(self.config_file, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            
            # 确保日志目录存在
            for handler_name, handler_config in config.get('handlers', {}).items():
                if 'filename' in handler_config:
                    log_file = self.project_root / handler_config['filename']
                    log_file.parent.mkdir(parents=True, exist_ok=True)
            
            # 应用配置
            logging.config.dictConfig(config)
            
            # 获取根logger并记录启动信息
            logger = self.get_logger('adaptive_headscarf')
            logger.info("=" * 60)
            logger.info("日志系统初始化完成")
            logger.info(f"项目根目录: {self.project_root}")
            logger.info(f"日志目录: {self.logs_dir}")
            logger.info(f"配置文件: {self.config_file}")
            logger.info("=" * 60)
            
        except Exception as e:
            # 如果配置失败，使用基本配置
            self._setup_basic_logging()
            logger = logging.getLogger('adaptive_headscarf')
            logger.error(f"日志配置加载失败，使用基本配置: {e}")
    
    def _create_default_config(self):
        """创建默认日志配置（如果配置文件不存在）"""
        default_config = {
            'version': 1,
            'disable_existing_loggers': False,
            'formatters': {
                'standard': {
                    'format': '%(asctime)s [%(levelname)8s] %(name)s.%(funcName)s:%(lineno)d - %(message)s',
                    'datefmt': '%Y-%m-%d %H:%M:%S'
                }
            },
            'handlers': {
                'console': {
                    'class': 'logging.StreamHandler',
                    'level': 'INFO',
                    'formatter': 'standard',
                    'stream': 'ext://sys.stdout'
                },
                'file_handler': {
                    'class': 'logging.handlers.RotatingFileHandler',
                    'level': 'DEBUG',
                    'formatter': 'standard',
                    'filename': 'logs/adaptive_headscarf.log',
                    'maxBytes': 10485760,
                    'backupCount': 5,
                    'encoding': 'utf8'
                }
            },
            'root': {
                'level': 'INFO',
                'handlers': ['console', 'file_handler']
            }
        }
        
        # 确保配置目录存在
        self.config_dir.mkdir(exist_ok=True)
        
        # 写入默认配置
        with open(self.config_file, 'w', encoding='utf-8') as f:
            yaml.dump(default_config, f, default_flow_style=False, allow_unicode=True)
    
    def _setup_basic_logging(self):
        """设置基本日志配置（备用方案）"""
        log_format = '%(asctime)s [%(levelname)8s] %(name)s.%(funcName)s:%(lineno)d - %(message)s'
        
        # 控制台处理器
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(log_format)
        console_handler.setFormatter(console_formatter)
        
        # 文件处理器
        log_file = self.logs_dir / 'adaptive_headscarf.log'
        file_handler = logging.handlers.RotatingFileHandler(
            log_file, maxBytes=10*1024*1024, backupCount=5, encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(log_format)
        file_handler.setFormatter(file_formatter)
        
        # 配置根logger
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.DEBUG)
        root_logger.addHandler(console_handler)
        root_logger.addHandler(file_handler)
    
    def get_logger(self, name: str) -> logging.Logger:
        """获取指定名称的logger"""
        return logging.getLogger(name)
    
    def get_module_logger(self, module_name: str) -> logging.Logger:
        """获取模块专用的logger"""
        logger_name = f"adaptive_headscarf.{module_name}"
        return logging.getLogger(logger_name)
    
    def log_exception(self, logger: logging.Logger, message: str = "发生异常"):
        """记录异常信息（包含完整堆栈跟踪）"""
        logger.error(f"{message}:")
        logger.error(traceback.format_exc())
    
    def log_performance_start(self, operation_name: str, logger: Optional[logging.Logger] = None):
        """开始性能监控"""
        if logger is None:
            logger = self.get_logger('adaptive_headscarf.performance')
        
        start_time = time.time()
        self.start_times[operation_name] = start_time
        logger.info(f"[PERF_START] {operation_name}")
        return start_time
    
    def log_performance_end(self, operation_name: str, logger: Optional[logging.Logger] = None) -> float:
        """结束性能监控并记录时间"""
        if logger is None:
            logger = self.get_logger('adaptive_headscarf.performance')
        
        end_time = time.time()
        start_time = self.start_times.get(operation_name)
        
        if start_time is not None:
            duration = end_time - start_time
            logger.info(f"[PERF_END] {operation_name} - 耗时: {duration:.3f}秒")
            
            # 存储性能数据
            if operation_name not in self.performance_data:
                self.performance_data[operation_name] = []
            self.performance_data[operation_name].append(duration)
            
            # 清除开始时间
            del self.start_times[operation_name]
            return duration
        else:
            logger.warning(f"[PERF_WARNING] 未找到操作 {operation_name} 的开始时间")
            return -1
    
    def log_color_debug(self, step: str, data: Dict[str, Any]):
        """专门用于颜色处理调试的日志"""
        logger = self.get_logger('adaptive_headscarf.color')
        logger.debug(f"[COLOR] {step}: {data}")
    
    def log_system_info(self):
        """记录系统信息"""
        logger = self.get_logger('adaptive_headscarf')
        
        logger.info("=" * 60)
        logger.info("系统信息")
        logger.info("=" * 60)
        logger.info(f"Python版本: {sys.version}")
        logger.info(f"平台: {sys.platform}")
        logger.info(f"工作目录: {os.getcwd()}")
        logger.info(f"项目根目录: {self.project_root}")
        
        # 记录重要的模块版本
        try:
            import gradio
            logger.info(f"Gradio版本: {gradio.__version__}")
        except ImportError:
            logger.warning("Gradio未安装")
        
        try:
            from PIL import Image
            logger.info(f"Pillow版本: {Image.__version__}")
        except ImportError:
            logger.warning("Pillow未安装")
        
        logger.info("=" * 60)
    
    def get_performance_summary(self) -> Dict[str, Dict[str, float]]:
        """获取性能统计摘要"""
        summary = {}
        for operation, times in self.performance_data.items():
            if times:
                summary[operation] = {
                    'count': len(times),
                    'total': sum(times),
                    'average': sum(times) / len(times),
                    'min': min(times),
                    'max': max(times)
                }
        return summary
    
    def log_performance_summary(self):
        """记录性能统计摘要"""
        logger = self.get_logger('adaptive_headscarf.performance')
        summary = self.get_performance_summary()
        
        if summary:
            logger.info("=" * 60)
            logger.info("性能统计摘要")
            logger.info("=" * 60)
            for operation, stats in summary.items():
                logger.info(f"{operation}:")
                logger.info(f"  执行次数: {stats['count']}")
                logger.info(f"  总耗时: {stats['total']:.3f}秒")
                logger.info(f"  平均耗时: {stats['average']:.3f}秒")
                logger.info(f"  最短耗时: {stats['min']:.3f}秒")
                logger.info(f"  最长耗时: {stats['max']:.3f}秒")
            logger.info("=" * 60)
    
    def cleanup_old_logs(self, days: int = 7):
        """清理超过指定天数的日志文件"""
        logger = self.get_logger('adaptive_headscarf')
        
        try:
            current_time = time.time()
            cutoff_time = current_time - (days * 24 * 60 * 60)
            
            removed_count = 0
            for log_file in self.logs_dir.glob('*.log*'):
                if log_file.stat().st_mtime < cutoff_time:
                    log_file.unlink()
                    removed_count += 1
                    logger.info(f"删除过期日志文件: {log_file.name}")
            
            if removed_count > 0:
                logger.info(f"清理完成，删除了 {removed_count} 个过期日志文件")
            else:
                logger.info("没有需要清理的过期日志文件")
                
        except Exception as e:
            logger.error(f"清理日志文件时出错: {e}")

# 全局日志管理器实例
_logger_manager = None

def get_logger_manager() -> LoggerManager:
    """获取全局日志管理器实例"""
    global _logger_manager
    if _logger_manager is None:
        _logger_manager = LoggerManager()
    return _logger_manager

def get_logger(name: str) -> logging.Logger:
    """便捷函数：获取logger"""
    return get_logger_manager().get_logger(name)

def get_module_logger(module_name: str) -> logging.Logger:
    """便捷函数：获取模块logger"""
    return get_logger_manager().get_module_logger(module_name)

def performance_monitor(operation_name: str = None):
    """装饰器：自动监控函数性能"""
    def decorator(func):
        nonlocal operation_name
        if operation_name is None:
            operation_name = f"{func.__module__}.{func.__name__}"
        
        @wraps(func)
        def wrapper(*args, **kwargs):
            manager = get_logger_manager()
            manager.log_performance_start(operation_name)
            try:
                result = func(*args, **kwargs)
                return result
            finally:
                manager.log_performance_end(operation_name)
        
        return wrapper
    return decorator

def log_exceptions(logger_name: str = 'adaptive_headscarf'):
    """装饰器：自动记录函数异常"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logger = get_logger(logger_name)
                get_logger_manager().log_exception(logger, f"函数 {func.__name__} 执行失败")
                raise
        return wrapper
    return decorator

# 初始化日志系统
def initialize_logging():
    """初始化日志系统"""
    manager = get_logger_manager()
    manager.log_system_info()
    return manager

# =============================================================================
# PSD Performance Monitor (merged from psd_logger_en.py)
# =============================================================================

class PerformanceMonitor:
    """Performance monitoring class for PSD operations"""
    
    def __init__(self):
        self.current_step = None
        self.step_start_time = None
        self.total_start_time = time.time()
        
    def start_step(self, step_name: str, description: str = ""):
        """Start a step"""
        self.current_step = step_name
        self.step_start_time = time.time()
        print(f"\n{step_name}")
        if description:
            print(f"   {description}")
    
    def log_info(self, message: str):
        """Log information"""
        print(f"   [INFO] {message}")
    
    def log_success(self, message: str):
        """Log success information"""
        print(f"   [SUCCESS] {message}")
    
    def log_warning(self, message: str):
        """Log warning information"""
        print(f"   [WARNING] {message}")
    
    def log_error(self, message: str):
        """Log error information"""
        print(f"   [ERROR] {message}")
    
    def end_step(self, success: bool = True):
        """End current step"""
        if self.step_start_time:
            duration = time.time() - self.step_start_time
            status = "[COMPLETE]" if success else "[FAILED]"
            print(f"   {status} ({duration:.2f}s)")
        self.current_step = None
        self.step_start_time = None
    
    def get_total_time(self) -> float:
        """Get total elapsed time"""
        return time.time() - self.total_start_time

def create_performance_monitor() -> PerformanceMonitor:
    """Create performance monitor (compatibility function)"""
    return PerformanceMonitor()

def log_system_info():
    """Log system information for PSD operations"""
    print("[SYSTEM INFO]:")
    
    # Memory information
    memory = psutil.virtual_memory()
    print(f"   Available memory: {memory.available / (1024**3):.1f} GB / {memory.total / (1024**3):.1f} GB")
    
    # CPU information
    cpu_count = psutil.cpu_count()
    print(f"   CPU cores: {cpu_count}")
    
    # Disk information
    disk = psutil.disk_usage('.')
    print(f"   Available disk: {disk.free / (1024**3):.1f} GB")

def estimate_processing_time(canvas_size: int, layer_count: int) -> float:
    """Estimate processing time for PSD operations"""
    # Experience-based formula: roughly 0.1 seconds per million pixels per layer
    pixels_million = (canvas_size * canvas_size) / 1_000_000
    base_time = pixels_million * layer_count * 0.1
    
    # Consider system performance factors
    memory = psutil.virtual_memory()
    memory_factor = min(1.5, max(0.5, 8 / (memory.available / (1024**3))))  # Adjust based on available memory
    
    return base_time * memory_factor

# =============================================================================

# 模块被导入时自动初始化
if __name__ != "__main__":
    initialize_logging()