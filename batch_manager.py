# 批量翻译任务管理
# 支持队列、并发、结果导出

import json
import time
import uuid
from typing import List, Dict, Optional, Callable
from dataclasses import dataclass, asdict
from enum import Enum
from datetime import datetime
import threading
from queue import Queue, PriorityQueue
import concurrent.futures

class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"           # 等待中
    QUEUED = "queued"             # 已入队
    PROCESSING = "processing"     # 处理中
    COMPLETED = "completed"       # 已完成
    FAILED = "failed"             # 失败
    CANCELLED = "cancelled"       # 已取消

class TaskPriority(Enum):
    """任务优先级"""
    LOW = 3
    NORMAL = 2
    HIGH = 1
    URGENT = 0

@dataclass
class TranslationTask:
    """单个翻译任务"""
    task_id: str
    job_id: str                    # 所属批量任务ID
    source_text: str
    target_language: str
    regulatory_region: str
    status: TaskStatus
    priority: TaskPriority
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    result: Optional[Dict] = None
    error: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 3

@dataclass
class BatchJob:
    """批量翻译任务"""
    job_id: str
    name: str
    description: str
    tasks: List[TranslationTask]
    status: TaskStatus
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    total_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    metadata: Dict = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class BatchTranslationManager:
    """批量翻译任务管理器"""
    
    def __init__(self, pipeline_factory: Callable, max_workers: int = 3):
        """
        Args:
            pipeline_factory: 创建翻译流水线的工厂函数
            max_workers: 最大并发数
        """
        self.pipeline_factory = pipeline_factory
        self.max_workers = max_workers
        
        # 任务队列
        self.task_queue = PriorityQueue()
        
        # 任务存储
        self.tasks: Dict[str, TranslationTask] = {}
        self.batch_jobs: Dict[str, BatchJob] = {}
        
        # 工作线程
        self.worker_thread = None
        self.is_running = False
        
        # 回调
        self.on_task_complete: Optional[Callable] = None
        self.on_batch_complete: Optional[Callable] = None
        
        # 持久化
        self.storage_path = "batch_jobs.json"
        self._load_jobs()
    
    def create_batch_job(self, name: str, description: str = "",
                        source_texts: List[str] = None,
                        target_language: str = "en",
                        regulatory_region: str = "CE",
                        priority: TaskPriority = TaskPriority.NORMAL) -> BatchJob:
        """创建批量翻译任务"""
        job_id = f"batch_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now().isoformat()
        
        tasks = []
        if source_texts:
            for i, text in enumerate(source_texts):
                task = TranslationTask(
                    task_id=f"{job_id}_task_{i}",
                    job_id=job_id,
                    source_text=text,
                    target_language=target_language,
                    regulatory_region=regulatory_region,
                    status=TaskStatus.PENDING,
                    priority=priority,
                    created_at=created_at
                )
                tasks.append(task)
                self.tasks[task.task_id] = task
        
        job = BatchJob(
            job_id=job_id,
            name=name,
            description=description,
            tasks=tasks,
            status=TaskStatus.PENDING,
            created_at=created_at,
            total_tasks=len(tasks)
        )
        
        self.batch_jobs[job_id] = job
        self._save_jobs()
        
        return job
    
    def add_task_to_batch(self, job_id: str, source_text: str,
                         target_language: str = None,
                         regulatory_region: str = None,
                         priority: TaskPriority = TaskPriority.NORMAL) -> Optional[TranslationTask]:
        """向批量任务添加单个任务"""
        job = self.batch_jobs.get(job_id)
        if not job:
            return None
        
        task_id = f"{job_id}_task_{len(job.tasks)}"
        created_at = datetime.now().isoformat()
        
        task = TranslationTask(
            task_id=task_id,
            job_id=job_id,
            source_text=source_text,
            target_language=target_language or job.tasks[0].target_language if job.tasks else "en",
            regulatory_region=regulatory_region or job.tasks[0].regulatory_region if job.tasks else "CE",
            status=TaskStatus.PENDING,
            priority=priority,
            created_at=created_at
        )
        
        job.tasks.append(task)
        job.total_tasks += 1
        self.tasks[task_id] = task
        self._save_jobs()
        
        return task
    
    def start_batch(self, job_id: str) -> bool:
        """启动批量任务"""
        job = self.batch_jobs.get(job_id)
        if not job or job.status != TaskStatus.PENDING:
            return False
        
        job.status = TaskStatus.PROCESSING
        job.started_at = datetime.now().isoformat()
        
        # 将任务加入队列
        for task in job.tasks:
            if task.status == TaskStatus.PENDING:
                task.status = TaskStatus.QUEUED
                # 优先级队列: (priority_value, created_at, task_id)
                self.task_queue.put((task.priority.value, task.created_at, task.task_id))
        
        # 启动工作线程
        if not self.is_running:
            self._start_workers()
        
        self._save_jobs()
        return True
    
    def _start_workers(self):
        """启动工作线程"""
        self.is_running = True
        self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self.worker_thread.start()
        print(f"[BatchManager] 工作线程已启动，并发数: {self.max_workers}")
    
    def _worker_loop(self):
        """工作线程主循环"""
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {}
            
            while self.is_running:
                try:
                    # 获取新任务
                    if not self.task_queue.empty() and len(futures) < self.max_workers:
                        _, _, task_id = self.task_queue.get(timeout=1)
                        task = self.tasks.get(task_id)
                        
                        if task and task.status == TaskStatus.QUEUED:
                            task.status = TaskStatus.PROCESSING
                            task.started_at = datetime.now().isoformat()
                            
                            future = executor.submit(self._execute_task, task)
                            futures[future] = task_id
                    
                    # 检查已完成的任务
                    done_futures = [f for f in futures if f.done()]
                    for future in done_futures:
                        task_id = futures.pop(future)
                        
                        try:
                            result = future.result()
                            self._handle_task_complete(task_id, result)
                        except Exception as e:
                            self._handle_task_error(task_id, str(e))
                    
                    time.sleep(0.1)
                    
                except Exception as e:
                    print(f"[BatchManager] 工作循环错误: {e}")
    
    def _execute_task(self, task: TranslationTask) -> Dict:
        """执行单个翻译任务"""
        pipeline = self.pipeline_factory()
        
        job = pipeline.run(
            source_text=task.source_text,
            target_language=task.target_language,
            regulatory_region=task.regulatory_region
        )
        
        return {
            "final_result": job.final_result,
            "stages": [{"stage": r.stage, "model": r.model_name, 
                       "confidence": r.confidence} for r in job.results],
            "status": job.status
        }
    
    def _handle_task_complete(self, task_id: str, result: Dict):
        """处理任务完成"""
        task = self.tasks.get(task_id)
        if not task:
            return
        
        task.status = TaskStatus.COMPLETED
        task.completed_at = datetime.now().isoformat()
        task.result = result
        
        # 更新批量任务统计
        job = self.batch_jobs.get(task.job_id)
        if job:
            job.completed_tasks += 1
            if job.completed_tasks + job.failed_tasks >= job.total_tasks:
                job.status = TaskStatus.COMPLETED
                job.completed_at = datetime.now().isoformat()
                if self.on_batch_complete:
                    self.on_batch_complete(job)
        
        self._save_jobs()
        
        if self.on_task_complete:
            self.on_task_complete(task)
        
        print(f"[BatchManager] 任务完成: {task_id}")
    
    def _handle_task_error(self, task_id: str, error: str):
        """处理任务错误"""
        task = self.tasks.get(task_id)
        if not task:
            return
        
        task.retry_count += 1
        
        if task.retry_count < task.max_retries:
            # 重试
            task.status = TaskStatus.QUEUED
            self.task_queue.put((task.priority.value, task.created_at, task_id))
            print(f"[BatchManager] 任务重试: {task_id} (第{task.retry_count}次)")
        else:
            # 标记失败
            task.status = TaskStatus.FAILED
            task.error = error
            task.completed_at = datetime.now().isoformat()
            
            job = self.batch_jobs.get(task.job_id)
            if job:
                job.failed_tasks += 1
            
            self._save_jobs()
            print(f"[BatchManager] 任务失败: {task_id} - {error}")
    
    def get_job_status(self, job_id: str) -> Optional[Dict]:
        """获取批量任务状态"""
        job = self.batch_jobs.get(job_id)
        if not job:
            return None
        
        return {
            "job_id": job.job_id,
            "name": job.name,
            "status": job.status.value,
            "total_tasks": job.total_tasks,
            "completed_tasks": job.completed_tasks,
            "failed_tasks": job.failed_tasks,
            "progress": job.completed_tasks / job.total_tasks if job.total_tasks > 0 else 0,
            "created_at": job.created_at,
            "started_at": job.started_at,
            "completed_at": job.completed_at
        }
    
    def get_job_results(self, job_id: str) -> List[Dict]:
        """获取批量任务结果"""
        job = self.batch_jobs.get(job_id)
        if not job:
            return []
        
        results = []
        for task in job.tasks:
            results.append({
                "task_id": task.task_id,
                "status": task.status.value,
                "source_text_preview": task.source_text[:100] + "..." if len(task.source_text) > 100 else task.source_text,
                "translation": task.result.get("final_result", "") if task.result else None,
                "error": task.error,
                "created_at": task.created_at,
                "completed_at": task.completed_at
            })
        
        return results
    
    def export_results(self, job_id: str, format: str = "json") -> str:
        """导出结果"""
        job = self.batch_jobs.get(job_id)
        if not job:
            return ""
        
        if format == "json":
            data = {
                "job_info": {
                    "job_id": job.job_id,
                    "name": job.name,
                    "description": job.description,
                    "status": job.status.value,
                    "created_at": job.created_at
                },
                "results": self.get_job_results(job_id)
            }
            return json.dumps(data, ensure_ascii=False, indent=2)
        
        elif format == "csv":
            import csv
            import io
            
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["Task ID", "Status", "Source", "Translation", "Error"])
            
            for task in job.tasks:
                writer.writerow([
                    task.task_id,
                    task.status.value,
                    task.source_text[:200],
                    task.result.get("final_result", "") if task.result else "",
                    task.error or ""
                ])
            
            return output.getvalue()
        
        elif format == "xlsx":
            # 需要 openpyxl
            try:
                import openpyxl
                from openpyxl import Workbook
                
                wb = Workbook()
                ws = wb.active
                ws.title = "翻译结果"
                
                # 表头
                ws.append(["Task ID", "Status", "Source", "Translation", "Error"])
                
                for task in job.tasks:
                    ws.append([
                        task.task_id,
                        task.status.value,
                        task.source_text[:200],
                        task.result.get("final_result", "") if task.result else "",
                        task.error or ""
                    ])
                
                filename = f"batch_{job_id}_results.xlsx"
                wb.save(filename)
                return filename
            except ImportError:
                return "错误：请安装 openpyxl: pip install openpyxl"
        
        return ""
    
    def cancel_job(self, job_id: str) -> bool:
        """取消批量任务"""
        job = self.batch_jobs.get(job_id)
        if not job or job.status not in [TaskStatus.PENDING, TaskStatus.PROCESSING]:
            return False
        
        job.status = TaskStatus.CANCELLED
        
        for task in job.tasks:
            if task.status in [TaskStatus.PENDING, TaskStatus.QUEUED]:
                task.status = TaskStatus.CANCELLED
        
        self._save_jobs()
        return True
    
    def list_jobs(self, status_filter: Optional[TaskStatus] = None) -> List[Dict]:
        """列出所有批量任务"""
        jobs = []
        for job in self.batch_jobs.values():
            if status_filter and job.status != status_filter:
                continue
            jobs.append(self.get_job_status(job.job_id))
        return sorted(jobs, key=lambda x: x["created_at"], reverse=True)
    
    def _save_jobs(self):
        """持久化任务数据"""
        data = {
            "batch_jobs": [
                {
                    **asdict(job),
                    "status": job.status.value,
                    "tasks": [
                        {
                            **asdict(task),
                            "status": task.status.value,
                            "priority": task.priority.value
                        }
                        for task in job.tasks
                    ]
                }
                for job in self.batch_jobs.values()
            ]
        }
        
        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _load_jobs(self):
        """加载任务数据"""
        try:
            with open(self.storage_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            for job_data in data.get("batch_jobs", []):
                job = BatchJob(
                    job_id=job_data["job_id"],
                    name=job_data["name"],
                    description=job_data["description"],
                    tasks=[],
                    status=TaskStatus(job_data["status"]),
                    created_at=job_data["created_at"],
                    started_at=job_data.get("started_at"),
                    completed_at=job_data.get("completed_at"),
                    total_tasks=job_data.get("total_tasks", 0),
                    completed_tasks=job_data.get("completed_tasks", 0),
                    failed_tasks=job_data.get("failed_tasks", 0),
                    metadata=job_data.get("metadata", {})
                )
                
                for task_data in job_data.get("tasks", []):
                    task = TranslationTask(
                        task_id=task_data["task_id"],
                        job_id=task_data["job_id"],
                        source_text=task_data["source_text"],
                        target_language=task_data["target_language"],
                        regulatory_region=task_data["regulatory_region"],
                        status=TaskStatus(task_data["status"]),
                        priority=TaskPriority(task_data["priority"]),
                        created_at=task_data["created_at"],
                        started_at=task_data.get("started_at"),
                        completed_at=task_data.get("completed_at"),
                        result=task_data.get("result"),
                        error=task_data.get("error"),
                        retry_count=task_data.get("retry_count", 0),
                        max_retries=task_data.get("max_retries", 3)
                    )
                    job.tasks.append(task)
                    self.tasks[task.task_id] = task
                
                self.batch_jobs[job.job_id] = job
        
        except FileNotFoundError:
            pass


# ============ 测试 ============

if __name__ == "__main__":
    print("=" * 60)
    print("批量翻译任务管理器测试")
    print("=" * 60)
    
    # 模拟流水线工厂
    def mock_pipeline_factory():
        from ivd_translator import TranslationPipeline
        return TranslationPipeline(None)
    
    manager = BatchTranslationManager(mock_pipeline_factory, max_workers=2)
    
    # 创建批量任务
    texts = [
        "【产品名称】检测试剂盒A",
        "【产品名称】检测试剂盒B",
        "【产品名称】检测试剂盒C",
    ]
    
    job = manager.create_batch_job(
        name="测试批量任务",
        description="测试批量翻译功能",
        source_texts=texts,
        target_language="en",
        regulatory_region="CE"
    )
    
    print(f"\n创建批量任务: {job.job_id}")
    print(f"任务数: {job.total_tasks}")
    
    # 查看状态
    status = manager.get_job_status(job.job_id)
    print(f"\n任务状态: {json.dumps(status, indent=2, ensure_ascii=False)}")
    
    # 列出任务
    jobs = manager.list_jobs()
    print(f"\n所有任务数: {len(jobs)}")
