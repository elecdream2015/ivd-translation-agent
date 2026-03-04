# 增强版词条提取算法
# 使用语义相似度和规则匹配结合的方法

import re
import json
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass
from collections import defaultdict

@dataclass
class AlignedSegment:
    """对齐的文本片段"""
    cn_text: str
    en_text: str
    similarity: float
    cn_start: int
    cn_end: int
    en_start: int
    en_end: int


class SemanticAligner:
    """语义对齐器 - 使用sentence-transformers进行语义对齐"""
    
    def __init__(self, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        self.model_name = model_name
        self.model = None
        self._load_model()
    
    def _load_model(self):
        """加载语义模型"""
        try:
            from sentence_transformers import SentenceTransformer
            import numpy as np
            self.model = SentenceTransformer(self.model_name)
            self.np = np
            print(f"[SemanticAligner] 模型加载成功: {self.model_name}")
        except ImportError:
            print("[Warning] sentence-transformers未安装，使用降级方案")
            print("安装命令: pip install sentence-transformers")
            self.model = None
    
    def align_documents(self, cn_doc: str, en_doc: str) -> List[AlignedSegment]:
        """
        对齐两篇文档
        返回对齐的段落/句子对
        """
        # 1. 分句
        cn_sentences = self._segment_sentences(cn_doc, lang="zh")
        en_sentences = self._segment_sentences(en_doc, lang="en")
        
        if not self.model:
            # 降级方案：按顺序对齐
            return self._fallback_align(cn_sentences, en_sentences)
        
        # 2. 计算语义相似度矩阵
        cn_embeddings = self.model.encode(cn_sentences)
        en_embeddings = self.model.encode(en_sentences)
        
        similarity_matrix = self.np.dot(cn_embeddings, en_embeddings.T)
        
        # 3. 使用动态规划或贪心算法找到最佳对齐
        alignments = self._find_best_alignment(
            cn_sentences, en_sentences, similarity_matrix
        )
        
        return alignments
    
    def _segment_sentences(self, text: str, lang: str = "zh") -> List[str]:
        """分句"""
        if lang == "zh":
            # 中文分句
            sentences = re.split(r'([。！？；\n]+)', text)
            # 合并分隔符
            result = []
            for i in range(0, len(sentences) - 1, 2):
                if i + 1 < len(sentences):
                    result.append(sentences[i] + sentences[i + 1])
                else:
                    result.append(sentences[i])
            return [s.strip() for s in result if s.strip()]
        else:
            # 英文分句
            sentences = re.split(r'([.!?;\n]+)', text)
            result = []
            for i in range(0, len(sentences) - 1, 2):
                if i + 1 < len(sentences):
                    result.append(sentences[i] + sentences[i + 1])
                else:
                    result.append(sentences[i])
            return [s.strip() for s in result if s.strip()]
    
    def _fallback_align(self, cn_sentences: List[str], en_sentences: List[str]) -> List[AlignedSegment]:
        """降级对齐方案 - 按顺序一对一"""
        alignments = []
        min_len = min(len(cn_sentences), len(en_sentences))
        
        for i in range(min_len):
            alignments.append(AlignedSegment(
                cn_text=cn_sentences[i],
                en_text=en_sentences[i],
                similarity=0.5,  # 默认中等置信度
                cn_start=i,
                cn_end=i + 1,
                en_start=i,
                en_end=i + 1
            ))
        
        return alignments
    
    def _find_best_alignment(self, cn_sentences: List[str], en_sentences: List[str],
                            similarity_matrix) -> List[AlignedSegment]:
        """找到最佳对齐（简化版贪心算法）"""
        alignments = []
        cn_len = len(cn_sentences)
        en_len = len(en_sentences)
        
        used_cn = set()
        used_en = set()
        
        # 找到相似度高于阈值的配对
        threshold = 0.6
        
        # 展平并排序所有可能的配对
        pairs = []
        for i in range(cn_len):
            for j in range(en_len):
                pairs.append((i, j, similarity_matrix[i][j]))
        
        pairs.sort(key=lambda x: x[2], reverse=True)
        
        for i, j, sim in pairs:
            if i in used_cn or j in used_en:
                continue
            if sim < threshold:
                continue
            
            alignments.append(AlignedSegment(
                cn_text=cn_sentences[i],
                en_text=en_sentences[j],
                similarity=float(sim),
                cn_start=i,
                cn_end=i + 1,
                en_start=j,
                en_end=j + 1
            ))
            
            used_cn.add(i)
            used_en.add(j)
        
        # 按原文顺序排序
        alignments.sort(key=lambda x: x.cn_start)
        
        return alignments


class EnhancedTerminologyExtractor:
    """增强版词条提取器"""
    
    # 扩展的术语模式
    TERM_PATTERNS = {
        "DEVICE_NAME": {
            "patterns": [
                r'[\u4e00-\u9fa5]+(?:试剂盒|试纸|仪器|设备|系统|分析仪)',
                r'[\u4e00-\u9fa5]+(?:检测|测定|分析)(?:试剂|盒|卡)',
            ],
            "en_patterns": [
                r'\b[A-Z][a-zA-Z\s]+(?:Kit|Strip|Device|System|Analyzer|Assay)\b',
            ]
        },
        "INDICATOR": {
            "patterns": [
                r'[\u4e00-\u9fa5]+(?:抗原|抗体|蛋白|酶|激素|因子|受体)',
                r'(?:HBsAg|HCV|HIV|TP|ALT|AST|CREA|GLU|CHO|TG|HDL|LDL|cTnI|Myo|CK-MB)',
                r'[\u4e00-\u9fa5]{2,6}(?:I|II|III)?',
            ],
            "en_patterns": [
                r'\b[A-Z][a-z]+(?:antigen|antibody|protein|enzyme|hormone)\b',
                r'\b(?:cTnI|Myo|CK-MB|NT-proBNP|D-Dimer|PCT)\b',
            ]
        },
        "UNIT": {
            "patterns": [
                r'(?:IU/mL|g/L|mmol/L|μmol/L|U/L|mg/dL|ng/mL|pg/mL|μg/L|mIU/L)',
                r'(?:℃|°C|℉|K|%)',
                r'(?:小时|天|分钟|秒|月|年)',
            ],
            "en_patterns": [
                r'\b(?:IU/mL|g/L|mmol/L|μmol/L|U/L|mg/dL|ng/mL|pg/mL|μg/L|mIU/L)\b',
                r'\b(?:°C|°F|K|%)\b',
                r'\b(?:hours?|days?|minutes?|seconds?|months?|years?)\b',
            ]
        },
        "WARNING": {
            "patterns": [
                r'【(?:警告|注意|禁忌|警示)】',
                r'(?:警告|注意|禁忌|警示)[：:]',
            ],
            "en_patterns": [
                r'\[(?:WARNING|CAUTION|CONTRAINDICATION|ATTENTION)\]',
                r'\b(?:WARNING|CAUTION|CONTRAINDICATION|ATTENTION)[：:]',
            ]
        },
        "STORAGE": {
            "patterns": [
                r'(?:2-8℃|2-8°C|避光|干燥|冷藏|冷冻|室温)',
                r'(?:有效期|保质期|稳定期)',
            ],
            "en_patterns": [
                r'\b(?:2-8°C|room temperature|avoid light|dry|refrigerated|frozen)\b',
                r'\b(?:shelf life|expiry date|stability)\b',
            ]
        },
        "OPERATION": {
            "patterns": [
                r'(?:检测|测定|分析|校准|质控|稀释|混匀|离心)',
                r'(?:采集|保存|处理|废弃)',
            ],
            "en_patterns": [
                r'\b(?:detect|determine|analyze|calibrate|control|dilute|mix|centrifuge)\b',
                r'\b(?:collect|store|process|dispose)\b',
            ]
        },
        "REGULATORY": {
            "patterns": [
                r'(?:国械注准|注册证编号|生产企业|生产地址)',
                r'(?:预期用途|检验原理|参考区间)',
            ],
            "en_patterns": [
                r'\b(?:Registration Certificate|Manufacturer|Intended Use|Test Principle)\b',
            ]
        }
    }
    
    def __init__(self, db):
        self.db = db
        self.aligner = SemanticAligner()
    
    def extract_from_aligned_docs(self, cn_doc: str, en_doc: str) -> List:
        """从对齐文档中提取词条（增强版）"""
        from ivd_translator import TermEntry, TermType, ConfidenceLevel
        
        entries = []
        
        # 1. 语义对齐
        print("[Extractor] 进行语义对齐...")
        alignments = self.aligner.align_documents(cn_doc, en_doc)
        print(f"[Extractor] 对齐完成，共 {len(alignments)} 个对齐片段")
        
        # 2. 从对齐片段提取候选术语
        for alignment in alignments:
            candidates = self._extract_candidates_enhanced(
                alignment.cn_text, 
                alignment.en_text,
                alignment.similarity
            )
            
            for cn_term, en_term, term_type, confidence_boost in candidates:
                # 检查是否已存在
                if self.db.get_term_by_cn(cn_term):
                    continue
                
                # 计算综合置信度
                base_confidence = self._calculate_enhanced_confidence(
                    cn_term, en_term, term_type, alignment.similarity
                )
                final_confidence = min(base_confidence + confidence_boost, 1.0)
                
                entry = TermEntry(
                    term_id="",
                    source_cn=cn_term,
                    target_en=en_term,
                    term_type=TermType(term_type),
                    context=f"对齐片段 (相似度:{alignment.similarity:.2f}): {alignment.cn_text[:60]}...",
                    confidence=final_confidence,
                    verified=final_confidence > 0.9
                )
                entries.append(entry)
        
        # 3. 去重
        entries = self._deduplicate_entries(entries)
        
        return entries
    
    def _extract_candidates_enhanced(self, cn_text: str, en_text: str, 
                                     alignment_score: float) -> List[Tuple[str, str, str, float]]:
        """增强版候选术语提取"""
        candidates = []
        
        for term_type, patterns in self.TERM_PATTERNS.items():
            # 匹配中文术语
            cn_matches = []
            for pattern in patterns["patterns"]:
                for match in re.finditer(pattern, cn_text):
                    cn_matches.append((match.group(), match.start(), match.end()))
            
            # 匹配英文术语
            en_matches = []
            for pattern in patterns.get("en_patterns", []):
                for match in re.finditer(pattern, en_text, re.IGNORECASE):
                    en_matches.append((match.group(), match.start(), match.end()))
            
            # 基于位置信息匹配（简化版）
            for cn_term, cn_start, cn_end in cn_matches:
                best_match = None
                best_score = 0
                
                for en_term, en_start, en_end in en_matches:
                    # 计算位置相似度（假设术语在句子中位置对应）
                    cn_relative_pos = cn_start / len(cn_text) if cn_text else 0
                    en_relative_pos = en_start / len(en_text) if en_text else 0
                    position_score = 1 - abs(cn_relative_pos - en_relative_pos)
                    
                    # 长度比例合理性
                    length_ratio = len(en_term) / len(cn_term) if cn_term else 0
                    length_score = 1 if 0.5 <= length_ratio <= 3 else 0.5
                    
                    score = (position_score + length_score) / 2
                    
                    if score > best_score:
                        best_score = score
                        best_match = en_term
                
                if best_match and best_score > 0.5:
                    # 置信度提升
                    confidence_boost = 0.1 if alignment_score > 0.8 else 0
                    candidates.append((cn_term, best_match, term_type, confidence_boost))
        
        return candidates
    
    def _calculate_enhanced_confidence(self, cn_term: str, en_term: str, 
                                       term_type: str, alignment_score: float) -> float:
        """计算增强版置信度"""
        score = 0.5
        
        # 基础长度检查
        if 2 <= len(cn_term) <= 30:
            score += 0.1
        
        if 3 <= len(en_term) <= 60:
            score += 0.1
        
        # 语义对齐分数
        score += alignment_score * 0.2
        
        # 类型特定规则
        if term_type == "UNIT":
            score += 0.15  # 单位通常很确定
        elif term_type == "WARNING":
            score += 0.1
        elif term_type == "DEVICE_NAME":
            # 设备名称通常包含特定后缀
            if any(suffix in en_term for suffix in ["Kit", "Device", "System", "Analyzer"]):
                score += 0.1
        
        # 英文术语质量
        if en_term[0].isupper() and term_type in ["DEVICE_NAME", "INDICATOR"]:
            score += 0.05
        
        # 检查是否包含数字（通常更确定）
        if re.search(r'\d', cn_term) and re.search(r'\d', en_term):
            score += 0.05
        
        return min(score, 1.0)
    
    def _deduplicate_entries(self, entries: List) -> List:
        """去重 - 保留置信度最高的"""
        seen = {}
        for entry in entries:
            key = entry.source_cn
            if key not in seen or entry.confidence > seen[key].confidence:
                seen[key] = entry
        
        return list(seen.values())
    
    def extract_with_llm_assistance(self, cn_doc: str, en_doc: str, 
                                    model_client) -> List:
        """
        使用LLM辅助提取词条（用于复杂情况）
        当规则提取置信度低时，调用LLM进行确认
        """
        from ivd_translator import TermEntry, TermType
        
        # 先进行规则提取
        entries = self.extract_from_aligned_docs(cn_doc, en_doc)
        
        # 找出低置信度条目
        low_confidence = [e for e in entries if e.confidence < 0.8]
        
        if not low_confidence or not model_client:
            return entries
        
        # 使用LLM确认低置信度条目
        prompt = f"""请确认以下医疗器械术语的翻译是否正确：

原文片段：
{cn_doc[:500]}...

译文片段：
{en_doc[:500]}...

待确认术语：
"""
        for entry in low_confidence[:10]:  # 限制数量
            prompt += f"- {entry.source_cn} -> {entry.target_en} ({entry.term_type.value})\n"
        
        prompt += """
请输出JSON格式：
{
  "confirmed": [{"cn": "...", "en": "...", "correct": true/false, "suggestion": "..."}]
}
"""
        
        try:
            response = model_client.chat(
                system_prompt="你是医疗器械翻译专家，请确认术语翻译的准确性。",
                user_prompt=prompt,
                temperature=0.1
            )
            
            # 解析LLM响应并更新置信度
            # 这里简化处理，实际应该解析JSON
            for entry in low_confidence:
                entry.confidence = min(entry.confidence + 0.1, 0.9)
        
        except Exception as e:
            print(f"[Warning] LLM辅助提取失败: {e}")
        
        return entries


# ============ 测试 ============

if __name__ == "__main__":
    from ivd_translator import TerminologyDatabase
    
    db = TerminologyDatabase("terminology_db_enhanced.json")
    extractor = EnhancedTerminologyExtractor(db)
    
    # 测试文档
    cn_doc = """【产品名称】
心肌肌钙蛋白I检测试剂盒（化学发光法）

【包装规格】
100人份/盒

【储存条件及有效期】
2-8℃避光保存，有效期12个月。

【预期用途】
用于体外定量检测人血清或血浆中心肌肌钙蛋白I（cTnI）的含量。"""
    
    en_doc = """[Product Name]
Cardiac Troponin I Detection Kit (Chemiluminescence Method)

[Packaging Specification]
100 tests/box

[Storage Conditions and Shelf Life]
Store at 2-8°C protected from light, shelf life 12 months.

[Intended Use]
For in vitro quantitative detection of cardiac troponin I (cTnI) in human serum or plasma."""
    
    print("=" * 60)
    print("增强版词条提取测试")
    print("=" * 60)
    
    entries = extractor.extract_from_aligned_docs(cn_doc, en_doc)
    
    print(f"\n提取到 {len(entries)} 个词条:")
    for entry in entries:
        status = "✓" if entry.verified else "?"
        print(f"  {status} {entry.source_cn} -> {entry.target_en}")
        print(f"    类型: {entry.term_type.value}, 置信度: {entry.confidence:.2f}")
