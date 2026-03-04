# 人工审核流程
# 支持词条审核和翻译结果审核

import json
import uuid
from typing import List, Dict, Optional, Callable
from dataclasses import dataclass, asdict
from enum import Enum
from datetime import datetime

class ReviewStatus(Enum):
    """审核状态"""
    PENDING = "pending"           # 待审核
    UNDER_REVIEW = "under_review" # 审核中
    APPROVED = "approved"         # 已通过
    REJECTED = "rejected"         # 已拒绝
    MODIFIED = "modified"         # 已修改

class ReviewType(Enum):
    """审核类型"""
    TERMINOLOGY = "terminology"   # 词条审核
    TRANSLATION = "translation"   # 翻译结果审核

@dataclass
class ReviewComment:
    """审核意见"""
    comment_id: str
    reviewer: str
    content: str
    created_at: str
    action: str  # approve, reject, modify

@dataclass
class TerminologyReviewItem:
    """词条审核项"""
    item_id: str
    source_cn: str
    proposed_en: str
    term_type: str
    confidence: float
    context: str
    status: ReviewStatus
    reviewer: Optional[str] = None
    final_en: Optional[str] = None
    comments: List[ReviewComment] = None
    created_at: str = ""
    reviewed_at: Optional[str] = None
    
    def __post_init__(self):
        if self.comments is None:
            self.comments = []

@dataclass
class TranslationReviewItem:
    """翻译审核项"""
    item_id: str
    job_id: str
    source_text: str
    translated_text: str
    stage_results: List[Dict]  # 各模型输出
    status: ReviewStatus
    reviewer: Optional[str] = None
    final_text: Optional[str] = None
    issues: List[str] = None
    comments: List[ReviewComment] = None
    created_at: str = ""
    reviewed_at: Optional[str] = None
    
    def __post_init__(self):
        if self.issues is None:
            self.issues = []
        if self.comments is None:
            self.comments = []


class HumanReviewManager:
    """人工审核管理器"""
    
    def __init__(self, terminology_db, storage_path: str = "review_queue.json"):
        self.db = terminology_db
        self.storage_path = storage_path
        
        # 审核队列
        self.terminology_queue: Dict[str, TerminologyReviewItem] = {}
        self.translation_queue: Dict[str, TranslationReviewItem] = {}
        
        # 审核历史
        self.review_history: List[Dict] = []
        
        # 回调
        self.on_terminology_approved: Optional[Callable] = None
        self.on_translation_approved: Optional[Callable] = None
        
        self._load_data()
    
    # ========== 词条审核 ==========
    
    def submit_terminology_for_review(self, source_cn: str, proposed_en: str,
                                      term_type: str, confidence: float,
                                      context: str = "") -> TerminologyReviewItem:
        """提交词条进行人工审核"""
        item_id = f"term_review_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now().isoformat()
        
        item = TerminologyReviewItem(
            item_id=item_id,
            source_cn=source_cn,
            proposed_en=proposed_en,
            term_type=term_type,
            confidence=confidence,
            context=context,
            status=ReviewStatus.PENDING,
            created_at=created_at
        )
        
        self.terminology_queue[item_id] = item
        self._save_data()
        
        print(f"[ReviewManager] 词条已提交审核: {source_cn} -> {proposed_en}")
        return item
    
    def submit_batch_terminology(self, entries: List[Dict]) -> List[TerminologyReviewItem]:
        """批量提交词条审核"""
        items = []
        for entry in entries:
            # 只提交低置信度或未验证的词条
            if entry.get("confidence", 1.0) < 0.9 or not entry.get("verified", False):
                item = self.submit_terminology_for_review(
                    source_cn=entry["source_cn"],
                    proposed_en=entry["target_en"],
                    term_type=entry.get("term_type", "其他"),
                    confidence=entry.get("confidence", 0.5),
                    context=entry.get("context", "")
                )
                items.append(item)
        return items
    
    def review_terminology(self, item_id: str, reviewer: str, action: str,
                          final_en: str = None, comment: str = "") -> bool:
        """
        审核词条
        action: approve, reject, modify
        """
        item = self.terminology_queue.get(item_id)
        if not item:
            return False
        
        reviewed_at = datetime.now().isoformat()
        
        # 添加审核意见
        review_comment = ReviewComment(
            comment_id=f"comment_{uuid.uuid4().hex[:8]}",
            reviewer=reviewer,
            content=comment,
            created_at=reviewed_at,
            action=action
        )
        item.comments.append(review_comment)
        
        # 处理审核结果
        if action == "approve":
            item.status = ReviewStatus.APPROVED
            item.final_en = item.proposed_en
            item.reviewer = reviewer
            item.reviewed_at = reviewed_at
            
            # 更新词条库
            from ivd_translator import TermEntry, TermType
            entry = TermEntry(
                term_id="",
                source_cn=item.source_cn,
                target_en=item.final_en,
                term_type=TermType(item.term_type),
                context=item.context,
                confidence=1.0,  # 人工审核后置信度为1
                verified=True
            )
            self.db.add_term(entry)
            self.db.save()
            
            if self.on_terminology_approved:
                self.on_terminology_approved(item)
            
            print(f"[ReviewManager] 词条已批准: {item.source_cn}")
        
        elif action == "reject":
            item.status = ReviewStatus.REJECTED
            item.reviewer = reviewer
            item.reviewed_at = reviewed_at
            print(f"[ReviewManager] 词条已拒绝: {item.source_cn}")
        
        elif action == "modify":
            item.status = ReviewStatus.MODIFIED
            item.final_en = final_en
            item.reviewer = reviewer
            item.reviewed_at = reviewed_at
            
            # 更新词条库
            from ivd_translator import TermEntry, TermType
            entry = TermEntry(
                term_id="",
                source_cn=item.source_cn,
                target_en=final_en,
                term_type=TermType(item.term_type),
                context=item.context,
                confidence=1.0,
                verified=True
            )
            self.db.add_term(entry)
            self.db.save()
            
            if self.on_terminology_approved:
                self.on_terminology_approved(item)
            
            print(f"[ReviewManager] 词条已修改并批准: {item.source_cn} -> {final_en}")
        
        self._save_data()
        return True
    
    def get_terminology_review_queue(self, status: ReviewStatus = None) -> List[TerminologyReviewItem]:
        """获取词条审核队列"""
        items = list(self.terminology_queue.values())
        if status:
            items = [i for i in items if i.status == status]
        return sorted(items, key=lambda x: x.created_at, reverse=True)
    
    # ========== 翻译审核 ==========
    
    def submit_translation_for_review(self, job_id: str, source_text: str,
                                      translated_text: str,
                                      stage_results: List[Dict],
                                      issues: List[str] = None) -> TranslationReviewItem:
        """提交翻译结果进行人工审核"""
        item_id = f"trans_review_{uuid.uuid4().hex[:12]}"
        created_at = datetime.now().isoformat()
        
        item = TranslationReviewItem(
            item_id=item_id,
            job_id=job_id,
            source_text=source_text,
            translated_text=translated_text,
            stage_results=stage_results,
            status=ReviewStatus.PENDING,
            issues=issues or [],
            created_at=created_at
        )
        
        self.translation_queue[item_id] = item
        self._save_data()
        
        print(f"[ReviewManager] 翻译结果已提交审核: {item_id}")
        return item
    
    def review_translation(self, item_id: str, reviewer: str, action: str,
                          final_text: str = None, comment: str = "") -> bool:
        """
        审核翻译结果
        action: approve, reject, modify
        """
        item = self.translation_queue.get(item_id)
        if not item:
            return False
        
        reviewed_at = datetime.now().isoformat()
        
        # 添加审核意见
        review_comment = ReviewComment(
            comment_id=f"comment_{uuid.uuid4().hex[:8]}",
            reviewer=reviewer,
            content=comment,
            created_at=reviewed_at,
            action=action
        )
        item.comments.append(review_comment)
        
        # 处理审核结果
        if action == "approve":
            item.status = ReviewStatus.APPROVED
            item.final_text = item.translated_text
            item.reviewer = reviewer
            item.reviewed_at = reviewed_at
            
            if self.on_translation_approved:
                self.on_translation_approved(item)
            
            print(f"[ReviewManager] 翻译已批准: {item_id}")
        
        elif action == "reject":
            item.status = ReviewStatus.REJECTED
            item.reviewer = reviewer
            item.reviewed_at = reviewed_at
            print(f"[ReviewManager] 翻译已拒绝: {item_id}")
        
        elif action == "modify":
            item.status = ReviewStatus.MODIFIED
            item.final_text = final_text
            item.reviewer = reviewer
            item.reviewed_at = reviewed_at
            
            if self.on_translation_approved:
                self.on_translation_approved(item)
            
            print(f"[ReviewManager] 翻译已修改并批准: {item_id}")
        
        self._save_data()
        return True
    
    def get_translation_review_queue(self, status: ReviewStatus = None) -> List[TranslationReviewItem]:
        """获取翻译审核队列"""
        items = list(self.translation_queue.values())
        if status:
            items = [i for i in items if i.status == status]
        return sorted(items, key=lambda x: x.created_at, reverse=True)
    
    # ========== 自动触发审核 ==========
    
    def auto_submit_low_confidence_terms(self, entries: List[Dict],
                                        threshold: float = 0.9) -> List[TerminologyReviewItem]:
        """自动提交低置信度词条"""
        low_confidence = [
            e for e in entries
            if e.get("confidence", 1.0) < threshold and not e.get("verified", False)
        ]
        
        if low_confidence:
            print(f"[ReviewManager] 自动提交 {len(low_confidence)} 个低置信度词条")
            return self.submit_batch_terminology(low_confidence)
        return []
    
    def auto_submit_translation_issues(self, job_result: Dict,
                                       confidence_threshold: float = 0.8) -> Optional[TranslationReviewItem]:
        """自动提交有问题的翻译结果"""
        # 检查是否有低置信度阶段
        low_confidence_stages = [
            s for s in job_result.get("stages", [])
            if s.get("confidence", 1.0) < confidence_threshold
        ]
        
        # 检查是否有发现问题
        has_issues = any(
            len(s.get("issues", [])) > 0
            for s in job_result.get("stages", [])
        )
        
        if low_confidence_stages or has_issues:
            return self.submit_translation_for_review(
                job_id=job_result.get("job_id", "unknown"),
                source_text=job_result.get("source_text", ""),
                translated_text=job_result.get("final_result", ""),
                stage_results=job_result.get("stages", []),
                issues=[f"Low confidence in {s['stage']}" for s in low_confidence_stages]
            )
        return None
    
    # ========== 统计和报告 ==========
    
    def get_statistics(self) -> Dict:
        """获取审核统计"""
        term_stats = {
            "pending": len([i for i in self.terminology_queue.values() if i.status == ReviewStatus.PENDING]),
            "approved": len([i for i in self.terminology_queue.values() if i.status == ReviewStatus.APPROVED]),
            "rejected": len([i for i in self.terminology_queue.values() if i.status == ReviewStatus.REJECTED]),
            "modified": len([i for i in self.terminology_queue.values() if i.status == ReviewStatus.MODIFIED]),
        }
        
        trans_stats = {
            "pending": len([i for i in self.translation_queue.values() if i.status == ReviewStatus.PENDING]),
            "approved": len([i for i in self.translation_queue.values() if i.status == ReviewStatus.APPROVED]),
            "rejected": len([i for i in self.translation_queue.values() if i.status == ReviewStatus.REJECTED]),
            "modified": len([i for i in self.translation_queue.values() if i.status == ReviewStatus.MODIFIED]),
        }
        
        return {
            "terminology": term_stats,
            "translation": trans_stats,
            "total_pending": term_stats["pending"] + trans_stats["pending"]
        }
    
    def generate_review_report(self, start_date: str = None, end_date: str = None) -> Dict:
        """生成审核报告"""
        # 过滤时间范围
        def in_date_range(item):
            if not start_date and not end_date:
                return True
            item_date = item.reviewed_at or item.created_at
            if start_date and item_date < start_date:
                return False
            if end_date and item_date > end_date:
                return False
            return True
        
        term_reviewed = [i for i in self.terminology_queue.values() 
                        if i.status != ReviewStatus.PENDING and in_date_range(i)]
        trans_reviewed = [i for i in self.translation_queue.values() 
                         if i.status != ReviewStatus.PENDING and in_date_range(i)]
        
        return {
            "period": {"start": start_date, "end": end_date},
            "terminology_reviewed": len(term_reviewed),
            "translation_reviewed": len(trans_reviewed),
            "terminology_by_action": {
                "approved": len([i for i in term_reviewed if i.status == ReviewStatus.APPROVED]),
                "rejected": len([i for i in term_reviewed if i.status == ReviewStatus.REJECTED]),
                "modified": len([i for i in term_reviewed if i.status == ReviewStatus.MODIFIED]),
            },
            "translation_by_action": {
                "approved": len([i for i in trans_reviewed if i.status == ReviewStatus.APPROVED]),
                "rejected": len([i for i in trans_reviewed if i.status == ReviewStatus.REJECTED]),
                "modified": len([i for i in trans_reviewed if i.status == ReviewStatus.MODIFIED]),
            }
        }
    
    # ========== 持久化 ==========
    
    def _save_data(self):
        """保存数据"""
        data = {
            "terminology_queue": [
                {
                    **asdict(item),
                    "status": item.status.value,
                    "comments": [
                        {**asdict(c), "action": c.action}
                        for c in item.comments
                    ]
                }
                for item in self.terminology_queue.values()
            ],
            "translation_queue": [
                {
                    **asdict(item),
                    "status": item.status.value,
                    "comments": [
                        {**asdict(c), "action": c.action}
                        for c in item.comments
                    ]
                }
                for item in self.translation_queue.values()
            ]
        }
        
        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _load_data(self):
        """加载数据"""
        try:
            with open(self.storage_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            for item_data in data.get("terminology_queue", []):
                item = TerminologyReviewItem(
                    item_id=item_data["item_id"],
                    source_cn=item_data["source_cn"],
                    proposed_en=item_data["proposed_en"],
                    term_type=item_data["term_type"],
                    confidence=item_data["confidence"],
                    context=item_data.get("context", ""),
                    status=ReviewStatus(item_data["status"]),
                    reviewer=item_data.get("reviewer"),
                    final_en=item_data.get("final_en"),
                    comments=[
                        ReviewComment(
                            comment_id=c["comment_id"],
                            reviewer=c["reviewer"],
                            content=c["content"],
                            created_at=c["created_at"],
                            action=c["action"]
                        )
                        for c in item_data.get("comments", [])
                    ],
                    created_at=item_data["created_at"],
                    reviewed_at=item_data.get("reviewed_at")
                )
                self.terminology_queue[item.item_id] = item
            
            for item_data in data.get("translation_queue", []):
                item = TranslationReviewItem(
                    item_id=item_data["item_id"],
                    job_id=item_data["job_id"],
                    source_text=item_data["source_text"],
                    translated_text=item_data["translated_text"],
                    stage_results=item_data.get("stage_results", []),
                    status=ReviewStatus(item_data["status"]),
                    reviewer=item_data.get("reviewer"),
                    final_text=item_data.get("final_text"),
                    issues=item_data.get("issues", []),
                    comments=[
                        ReviewComment(
                            comment_id=c["comment_id"],
                            reviewer=c["reviewer"],
                            content=c["content"],
                            created_at=c["created_at"],
                            action=c["action"]
                        )
                        for c in item_data.get("comments", [])
                    ],
                    created_at=item_data["created_at"],
                    reviewed_at=item_data.get("reviewed_at")
                )
                self.translation_queue[item.item_id] = item
        
        except FileNotFoundError:
            pass


# ============ 测试 ============

if __name__ == "__main__":
    from ivd_translator import TerminologyDatabase
    
    print("=" * 60)
    print("人工审核流程测试")
    print("=" * 60)
    
    db = TerminologyDatabase("test_review_db.json")
    manager = HumanReviewManager(db)
    
    # 测试词条审核
    print("\n--- 词条审核测试 ---")
    item = manager.submit_terminology_for_review(
        source_cn="心肌肌钙蛋白",
        proposed_en="Cardiac Troponin",
        term_type="检测指标",
        confidence=0.75,
        context="用于心肌梗死检测"
    )
    print(f"提交词条审核: {item.item_id}")
    
    # 模拟审核
    manager.review_terminology(
        item_id=item.item_id,
        reviewer="审核员A",
        action="modify",
        final_en="Cardiac Troponin I",
        comment="应指定为cTnI"
    )
    print(f"审核完成，词条库更新: {len(db.get_all_terms())} 条")
    
    # 测试翻译审核
    print("\n--- 翻译审核测试 ---")
    trans_item = manager.submit_translation_for_review(
        job_id="job_001",
        source_text="【警告】仅供体外诊断使用",
        translated_text="[Warning] For in vitro diagnostic use only",
        stage_results=[
            {"stage": "initial", "model": "GPT-4", "confidence": 0.95}
        ],
        issues=[]
    )
    print(f"提交翻译审核: {trans_item.item_id}")
    
    manager.review_translation(
        item_id=trans_item.item_id,
        reviewer="审核员B",
        action="approve",
        comment="翻译准确"
    )
    
    # 统计
    print("\n--- 审核统计 ---")
    stats = manager.get_statistics()
    print(json.dumps(stats, indent=2, ensure_ascii=False))
