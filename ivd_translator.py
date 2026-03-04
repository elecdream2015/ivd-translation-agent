# IVD Translation Agent - MVP
# 医疗器械说明书多语言翻译Agent - 最小可行版本

import json
import re
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, asdict
from enum import Enum
import hashlib

class TermType(Enum):
    """术语类型"""
    DEVICE_NAME = "器械名称"
    INDICATOR = "检测指标"
    UNIT = "计量单位"
    OPERATION = "操作动词"
    WARNING = "警告标识"
    CONTRAINDICATION = "禁忌症"
    STORAGE = "储存条件"
    OTHER = "其他"

class ConfidenceLevel(Enum):
    """置信度等级"""
    HIGH = "high"      # >0.9，直接入库
    MEDIUM = "medium"  # 0.7-0.9，建议确认
    LOW = "low"        # <0.7，必须人工确认

@dataclass
class TermEntry:
    """词条条目"""
    term_id: str
    source_cn: str
    target_en: str
    term_type: TermType
    context: str = ""
    source_doc: str = ""
    confidence: float = 0.0
    verified: bool = False
    regulatory_ref: str = ""
    
    def to_dict(self):
        return {
            "term_id": self.term_id,
            "source_cn": self.source_cn,
            "target_en": self.target_en,
            "term_type": self.term_type.value,
            "context": self.context,
            "source_doc": self.source_doc,
            "confidence": self.confidence,
            "verified": self.verified,
            "regulatory_ref": self.regulatory_ref
        }
    
    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            term_id=data["term_id"],
            source_cn=data["source_cn"],
            target_en=data["target_en"],
            term_type=TermType(data.get("term_type", "其他")),
            context=data.get("context", ""),
            source_doc=data.get("source_doc", ""),
            confidence=data.get("confidence", 0.0),
            verified=data.get("verified", False),
            regulatory_ref=data.get("regulatory_ref", "")
        )

class TerminologyDatabase:
    """词条库管理"""
    
    def __init__(self, db_path: str = "terminology_db.json"):
        self.db_path = db_path
        self.terms: Dict[str, TermEntry] = {}  # term_id -> entry
        self.cn_index: Dict[str, str] = {}     # source_cn -> term_id
        self.load()
    
    def load(self):
        """加载词条库"""
        try:
            with open(self.db_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for item in data:
                    entry = TermEntry.from_dict(item)
                    self.terms[entry.term_id] = entry
                    self.cn_index[entry.source_cn] = entry.term_id
        except FileNotFoundError:
            pass
    
    def save(self):
        """保存词条库"""
        data = [term.to_dict() for term in self.terms.values()]
        with open(self.db_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def add_term(self, entry: TermEntry) -> str:
        """添加词条"""
        if not entry.term_id:
            entry.term_id = self._generate_id(entry.source_cn)
        self.terms[entry.term_id] = entry
        self.cn_index[entry.source_cn] = entry.term_id
        return entry.term_id
    
    def get_term_by_cn(self, source_cn: str) -> Optional[TermEntry]:
        """通过中文查询词条"""
        term_id = self.cn_index.get(source_cn)
        return self.terms.get(term_id) if term_id else None
    
    def search_terms(self, query: str) -> List[TermEntry]:
        """搜索词条"""
        results = []
        for term in self.terms.values():
            if query in term.source_cn or query in term.target_en:
                results.append(term)
        return results
    
    def get_all_terms(self) -> List[TermEntry]:
        """获取所有词条"""
        return list(self.terms.values())
    
    def _generate_id(self, text: str) -> str:
        """生成词条ID"""
        return hashlib.md5(text.encode()).hexdigest()[:12]


class TerminologyExtractor:
    """词条提取器 - 从对照文档中提取术语"""
    
    # 医疗器械常见术语模式
    TERM_PATTERNS = {
        TermType.DEVICE_NAME: [
            r'[\u4e00-\u9fa5]+(?:试剂|试纸|仪器|设备|系统)',
            r'[\u4e00-\u9fa5]+(?:检测|测定|分析)',
        ],
        TermType.INDICATOR: [
            r'[\u4e00-\u9fa5]+(?:抗原|抗体|蛋白|酶|激素)',
            r'(?:HBsAg|HCV|HIV|TP|ALT|AST|CREA|GLU|CHO|TG|HDL|LDL)',
        ],
        TermType.UNIT: [
            r'(?:IU/mL|g/L|mmol/L|μmol/L|U/L|mg/dL|ng/mL|pg/mL)',
            r'(?:℃|°C|℃|%)',
        ],
        TermType.WARNING: [
            r'【(?:警告|注意|禁忌|警示)】',
            r'(?:警告|注意|禁忌|警示)：',
        ],
        TermType.STORAGE: [
            r'(?:2-8℃|2-8°C|避光|干燥|冷藏|冷冻)',
        ],
    }
    
    def __init__(self, db: TerminologyDatabase):
        self.db = db
    
    def extract_from_aligned_docs(self, cn_doc: str, en_doc: str) -> List[TermEntry]:
        """
        从对齐的中英文文档中提取词条
        MVP版本使用简单启发式方法
        """
        entries = []
        
        # 1. 简单句子对齐（按行分割）
        cn_lines = [l.strip() for l in cn_doc.split('\n') if l.strip()]
        en_lines = [l.strip() for l in en_doc.split('\n') if l.strip()]
        
        # 2. 识别候选术语对
        for i, (cn_line, en_line) in enumerate(zip(cn_lines, en_lines)):
            candidates = self._extract_candidates(cn_line, en_line)
            
            for cn_term, en_term, term_type in candidates:
                # 检查是否已存在
                if self.db.get_term_by_cn(cn_term):
                    continue
                
                # 计算置信度
                confidence = self._calculate_confidence(cn_term, en_term, term_type)
                
                entry = TermEntry(
                    term_id="",
                    source_cn=cn_term,
                    target_en=en_term,
                    term_type=term_type,
                    context=f"Line {i+1}: {cn_line[:50]}...",
                    confidence=confidence,
                    verified=confidence > 0.9
                )
                entries.append(entry)
        
        return entries
    
    def _extract_candidates(self, cn_line: str, en_line: str) -> List[Tuple[str, str, TermType]]:
        """提取候选术语对"""
        candidates = []
        
        # 按类型匹配
        for term_type, patterns in self.TERM_PATTERNS.items():
            for pattern in patterns:
                matches = re.finditer(pattern, cn_line)
                for match in matches:
                    cn_term = match.group()
                    # MVP简化：假设英文行对应位置有对应术语
                    # 实际应该用更复杂的对齐算法
                    en_term = self._find_en_equivalent(cn_term, cn_line, en_line)
                    if en_term:
                        candidates.append((cn_term, en_term, term_type))
        
        return candidates
    
    def _find_en_equivalent(self, cn_term: str, cn_line: str, en_line: str) -> Optional[str]:
        """
        查找英文对应术语（简化版）
        实际应该用词对齐算法如IBM Model 1或神经对齐
        """
        # MVP：返回英文行中长度适中的大写/首字母大写单词
        words = re.findall(r'[A-Z][a-zA-Z\s]+(?:\([^)]+\))?', en_line)
        if words:
            # 选择最长的一个作为候选
            return max(words, key=len).strip()
        return None
    
    def _calculate_confidence(self, cn_term: str, en_term: str, term_type: TermType) -> float:
        """计算置信度"""
        score = 0.5
        
        # 长度合理性
        if 2 <= len(cn_term) <= 20:
            score += 0.1
        
        # 英文术语长度
        if 3 <= len(en_term) <= 50:
            score += 0.1
        
        # 类型特定规则
        if term_type == TermType.UNIT:
            # 单位通常很确定
            score += 0.2
        elif term_type == TermType.WARNING:
            # 警告标识标准化程度高
            score += 0.15
        
        # 英文包含中文拼音或明显对应
        if any(cn_char in en_term.lower() for cn_char in cn_term[:2]):
            score -= 0.1  # 可能是音译，置信度降低
        
        return min(score, 1.0)


# ============ 翻译流水线 ============

@dataclass
class TranslationResult:
    """翻译结果"""
    original: str
    translation: str
    stage: str
    model_name: str
    term_usage: List[Dict]  # 使用的词条
    issues: List[str]       # 发现的问题
    confidence: float

@dataclass
class TranslationJob:
    """翻译任务"""
    job_id: str
    source_text: str
    target_language: str
    terminology_db: TerminologyDatabase
    results: List[TranslationResult] = None
    final_result: str = ""
    status: str = "pending"  # pending, translating, reviewing, finalizing, completed, error
    
    def __post_init__(self):
        if self.results is None:
            self.results = []


class ModelA_Translator:
    """
    模型A：初译引擎
    职责：基于词条库进行术语一致的初译
    """
    
    SYSTEM_PROMPT = """你是医疗器械说明书翻译专家（初译阶段）。

【核心任务】
将中文IVD说明书翻译成英文，严格遵循以下规则：

1. 【术语强制】必须使用提供的词条库译文，禁止同义替换
2. 【数字锁定】所有数字、单位、百分比、温度、时间必须原样保留
3. 【结构保持】段落结构、列表层级、警告标识必须一一对应
4. 【客观陈述】禁止添加原文没有的形容词、副词、强调词
5. 【法规敏感词】涉及"禁忌症"、"注意事项"、"警告"等，使用标准法规用语

【输出格式】
TRANSLATION:
[你的译文]

TERMS_USED:
- 中文术语 | 英文译文 | 词条ID

NUMBERS_CHECK:
- [原文数字] -> [译文数字]"""

    def __init__(self, model_client=None):
        self.model_name = "Model-A-Translator"
        self.client = model_client
    
    def translate(self, job: TranslationJob) -> TranslationResult:
        """执行初译"""
        # 准备词条库上下文
        terms_context = self._prepare_terms_context(job.terminology_db)
        
        # 构建提示词
        prompt = f"""{self.SYSTEM_PROMPT}

【可用词条库】
{terms_context}

【待翻译文本】
{job.source_text}

请进行初译。"""
        
        # 调用模型（MVP用模拟实现）
        translation = self._call_model(prompt)
        
        # 解析结果
        parsed = self._parse_translation(translation)
        
        return TranslationResult(
            original=job.source_text,
            translation=parsed["translation"],
            stage="initial_translation",
            model_name=self.model_name,
            term_usage=parsed["terms_used"],
            issues=[],
            confidence=0.85
        )
    
    def _prepare_terms_context(self, db: TerminologyDatabase) -> str:
        """准备词条库上下文"""
        terms = db.get_all_terms()
        lines = []
        for term in terms[:50]:  # MVP限制数量
            lines.append(f"- {term.source_cn} | {term.target_en} | {term.term_id}")
        return "\n".join(lines) if lines else "（暂无词条）"
    
    def _call_model(self, prompt: str) -> str:
        """调用模型（MVP模拟）"""
        # 实际应调用OpenAI/Claude等API
        # 这里返回模拟结果
        return """TRANSLATION:
[Simulated translation based on terminology database]

TERMS_USED:
- 检测 | Detection | term_001

NUMBERS_CHECK:
- 2-8℃ -> 2-8°C"""
    
    def _parse_translation(self, raw: str) -> dict:
        """解析翻译结果"""
        # 简化解析
        return {
            "translation": raw.split("TRANSLATION:")[1].split("TERMS_USED:")[0].strip() if "TRANSLATION:" in raw else raw,
            "terms_used": []
        }


class ModelB_Reviewer:
    """
    模型B：准确性校核
    职责：检查医学准确性、数字单位、逻辑一致性
    """
    
    SYSTEM_PROMPT = """你是医疗器械说明书审核专家（准确性校核阶段）。

【核心任务】
审核初译结果的医学准确性，输出校核报告。

【检查清单】
□ 医学术语使用是否正确
□ 数字、单位是否准确无误
□ 检测范围、灵敏度等参数是否一致
□ 操作步骤逻辑是否通顺
□ 是否存在漏译、错译

【输出格式】
REVIEW_REPORT:
- 通过项：[列出通过的检查]
- 问题项：[列出发现的问题，含具体位置和建议修改]

CORRECTED_TRANSLATION:
[修正后的译文，如无问题则与初译一致]

CONFIDENCE_SCORE: [0-1]"""

    def __init__(self, model_client=None):
        self.model_name = "Model-B-Reviewer"
        self.client = model_client
    
    def review(self, job: TranslationJob, initial_result: TranslationResult) -> TranslationResult:
        """执行校核"""
        prompt = f"""{self.SYSTEM_PROMPT}

【原文】
{job.source_text}

【初译结果】
{initial_result.translation}

【使用的词条】
{json.dumps(initial_result.term_usage, ensure_ascii=False)}

请进行准确性校核。"""
        
        review_output = self._call_model(prompt)
        parsed = self._parse_review(review_output)
        
        return TranslationResult(
            original=job.source_text,
            translation=parsed["corrected_translation"],
            stage="accuracy_review",
            model_name=self.model_name,
            term_usage=initial_result.term_usage,
            issues=parsed["issues"],
            confidence=parsed["confidence"]
        )
    
    def _call_model(self, prompt: str) -> str:
        """调用模型（MVP模拟）"""
        return """REVIEW_REPORT:
- 通过项：术语使用正确，数字单位一致
- 问题项：无

CORRECTED_TRANSLATION:
[Same as initial]

CONFIDENCE_SCORE: 0.92"""
    
    def _parse_review(self, raw: str) -> dict:
        """解析校核结果"""
        return {
            "corrected_translation": raw.split("CORRECTED_TRANSLATION:")[1].split("CONFIDENCE_SCORE:")[0].strip() if "CORRECTED_TRANSLATION:" in raw else raw,
            "issues": [],
            "confidence": 0.92
        }


class ModelC_FinalReviewer:
    """
    模型C：合规性终审
    职责：检查法规符合性、警告标识、禁忌症表述
    """
    
    SYSTEM_PROMPT = """你是医疗器械法规专家（合规性终审阶段）。

【核心任务】
终审译文是否符合目标市场法规要求。

【法规检查清单】
□ 警告/注意事项标识是否符合ISO 15223-1
□ 禁忌症表述是否标准
□ 储存条件标识是否正确
□ 制造商信息格式是否规范
□ 预期用途描述是否合规

【输出格式】
FINAL_REPORT:
- 合规项：[符合法规要求的项目]
- 风险项：[可能存在的合规风险]

FINAL_TRANSLATION:
[最终审定译文]

APPROVAL_STATUS: [APPROVED / NEEDS_HUMAN_REVIEW / REJECTED]

REQUIRED_HUMAN_REVIEW: [如需要人工确认的项目]"""

    def __init__(self, model_client=None, regulatory_region: str = "CE"):
        self.model_name = "Model-C-FinalReviewer"
        self.client = model_client
        self.regulatory_region = regulatory_region
    
    def final_review(self, job: TranslationJob, reviewed_result: TranslationResult) -> TranslationResult:
        """执行终审"""
        prompt = f"""{self.SYSTEM_PROMPT}

【目标市场】{self.regulatory_region}

【原文】
{job.source_text}

【待终审译文】
{reviewed_result.translation}

【前期发现的问题】
{json.dumps(reviewed_result.issues, ensure_ascii=False)}

请进行合规性终审。"""
        
        final_output = self._call_model(prompt)
        parsed = self._parse_final_review(final_output)
        
        return TranslationResult(
            original=job.source_text,
            translation=parsed["final_translation"],
            stage="compliance_final_review",
            model_name=self.model_name,
            term_usage=reviewed_result.term_usage,
            issues=parsed["risks"],
            confidence=0.88 if parsed["status"] == "APPROVED" else 0.6
        )
    
    def _call_model(self, prompt: str) -> str:
        """调用模型（MVP模拟）"""
        return """FINAL_REPORT:
- 合规项：术语使用规范，储存条件标识正确
- 风险项：无重大合规风险

FINAL_TRANSLATION:
[Final approved translation]

APPROVAL_STATUS: APPROVED

REQUIRED_HUMAN_REVIEW: []"""
    
    def _parse_final_review(self, raw: str) -> dict:
        """解析终审结果"""
        return {
            "final_translation": raw.split("FINAL_TRANSLATION:")[1].split("APPROVAL_STATUS:")[0].strip() if "FINAL_TRANSLATION:" in raw else raw,
            "risks": [],
            "status": "APPROVED"
        }


class TranslationPipeline:
    """翻译流水线编排器"""
    
    def __init__(self, terminology_db: TerminologyDatabase):
        self.db = terminology_db
        self.model_a = ModelA_Translator()
        self.model_b = ModelB_Reviewer()
        self.model_c = ModelC_FinalReviewer()
    
    def run(self, source_text: str, target_language: str = "en", 
            regulatory_region: str = "CE") -> TranslationJob:
        """运行完整翻译流程"""
        
        job = TranslationJob(
            job_id=self._generate_job_id(),
            source_text=source_text,
            target_language=target_language,
            terminology_db=self.db
        )
        
        print(f"[Pipeline] 开始翻译任务 {job.job_id}")
        
        # Stage 1: 初译
        print("[Stage 1/3] 初译...")
        job.status = "translating"
        result_a = self.model_a.translate(job)
        job.results.append(result_a)
        
        # Stage 2: 准确性校核
        print("[Stage 2/3] 准确性校核...")
        job.status = "reviewing"
        result_b = self.model_b.review(job, result_a)
        job.results.append(result_b)
        
        # Stage 3: 合规性终审
        print("[Stage 3/3] 合规性终审...")
        job.status = "finalizing"
        result_c = self.model_c.final_review(job, result_b)
        job.results.append(result_c)
        
        # 冲突检查（简化版）
        conflicts = self._check_conflicts(job.results)
        if conflicts:
            print(f"[Warning] 发现 {len(conflicts)} 处冲突，需要仲裁")
            result_c = self._arbitrate(job, conflicts, result_c)
        
        job.final_result = result_c.translation
        job.status = "completed"
        
        print(f"[Pipeline] 翻译任务完成 {job.job_id}")
        return job
    
    def _generate_job_id(self) -> str:
        import time
        return f"trans_{int(time.time())}"
    
    def _check_conflicts(self, results: List[TranslationResult]) -> List[dict]:
        """检查模型间冲突"""
        conflicts = []
        # MVP简化：检查置信度差异
        confidences = [r.confidence for r in results]
        if max(confidences) - min(confidences) > 0.2:
            conflicts.append({
                "type": "confidence_divergence",
                "details": f"置信度差异: {max(confidences) - min(confidences)}"
            })
        return conflicts
    
    def _arbitrate(self, job: TranslationJob, conflicts: List[dict], 
                   final_result: TranslationResult) -> TranslationResult:
        """冲突仲裁"""
        # MVP：以模型C结果为准
        print("[Arbitration] 以终审模型结果为准")
        return final_result


# ============ CLI 接口 ============

def main():
    """主入口"""
    print("=" * 60)
    print("IVD Translation Agent - MVP")
    print("医疗器械说明书多语言翻译Agent")
    print("=" * 60)
    
    # 初始化词条库
    db = TerminologyDatabase("terminology_db.json")
    print(f"\n[系统] 词条库加载完成，共 {len(db.get_all_terms())} 条术语")
    
    # 演示：从对照文档提取词条
    print("\n--- 词条提取演示 ---")
    sample_cn = """检测试剂盒
储存条件：2-8℃
【警告】仅供体外诊断使用"""
    
    sample_en = """Detection Kit
Storage conditions: 2-8°C
[Warning] For in vitro diagnostic use only"""
    
    extractor = TerminologyExtractor(db)
    new_terms = extractor.extract_from_aligned_docs(sample_cn, sample_en)
    
    print(f"从示例文档提取到 {len(new_terms)} 个候选词条:")
    for term in new_terms:
        print(f"  - {term.source_cn} -> {term.target_en} ({term.term_type.value}, 置信度:{term.confidence:.2f})")
        db.add_term(term)
    
    db.save()
    print(f"[系统] 词条库已更新，当前共 {len(db.get_all_terms())} 条术语")
    
    # 演示：翻译流程
    print("\n--- 翻译流水线演示 ---")
    sample_text = """【产品名称】
心肌肌钙蛋白I检测试剂盒（化学发光法）

【储存条件】
2-8℃避光保存，有效期12个月。

【预期用途】
用于体外定量检测人血清或血浆中心肌肌钙蛋白I（cTnI）的含量。"""
    
    pipeline = TranslationPipeline(db)
    job = pipeline.run(sample_text, target_language="en", regulatory_region="CE")
    
    print("\n--- 翻译结果 ---")
    print(f"任务ID: {job.job_id}")
    print(f"最终状态: {job.status}")
    print("\n各阶段结果:")
    for i, result in enumerate(job.results, 1):
        print(f"  Stage {i}: {result.model_name}")
        print(f"    - 置信度: {result.confidence}")
        print(f"    - 发现问题: {len(result.issues)} 个")
    
    print("\n--- 最终译文 ---")
    print(job.final_result)
    
    print("\n" + "=" * 60)
    print("MVP演示完成")
    print("=" * 60)


if __name__ == "__main__":
    main()
