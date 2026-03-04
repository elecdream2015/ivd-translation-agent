# PDF文档解析器
# 支持IVD说明书的结构化解析

import re
import json
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from enum import Enum

class SectionType(Enum):
    """说明书章节类型"""
    PRODUCT_NAME = "产品名称"
    PACKAGING = "包装规格"
    INTENDED_USE = "预期用途"
    TEST_PRINCIPLE = "检验原理"
    COMPONENTS = "主要组成成分"
    STORAGE = "储存条件及有效期"
    INSTRUMENT = "适用仪器"
    SAMPLE = "样本要求"
    TEST_METHOD = "检验方法"
    INTERPRETATION = "检验结果的解释"
    LIMITATIONS = "检验方法的局限性"
    PERFORMANCE = "产品性能指标"
    WARNINGS = "注意事项"
    PRECAUTIONS = "警告"
    REFERENCES = "参考文献"
    MANUFACTURER = "生产企业"
    REGISTRATION = "医疗器械注册证编号"
    OTHER = "其他"

@dataclass
class DocumentSection:
    """文档章节"""
    section_type: SectionType
    title: str
    content: str
    order: int
    level: int  # 标题层级

@dataclass
class ParsedDocument:
    """解析后的文档"""
    title: str
    sections: List[DocumentSection]
    metadata: Dict[str, str]
    raw_text: str


class PDFDocumentParser:
    """PDF文档解析器"""
    
    # 章节标题模式（中文）
    CN_SECTION_PATTERNS = {
        SectionType.PRODUCT_NAME: [
            r'【产品名称】',
            r'产品名称[：:]',
            r'^(?:产品|试剂)名称',
        ],
        SectionType.PACKAGING: [
            r'【包装规格】',
            r'包装规格[：:]',
        ],
        SectionType.INTENDED_USE: [
            r'【预期用途】',
            r'预期用途[：:]',
            r'适用范围[：:]',
        ],
        SectionType.TEST_PRINCIPLE: [
            r'【检验原理】',
            r'检验原理[：:]',
            r'检测原理[：:]',
            r'测定原理[：:]',
        ],
        SectionType.COMPONENTS: [
            r'【主要组成成分】',
            r'主要组成成分[：:]',
            r'试剂盒组成[：:]',
        ],
        SectionType.STORAGE: [
            r'【储存条件及有效期】',
            r'储存条件[：:]',
            r'保存条件[：:]',
            r'有效期[：:]',
        ],
        SectionType.INSTRUMENT: [
            r'【适用仪器】',
            r'适用仪器[：:]',
        ],
        SectionType.SAMPLE: [
            r'【样本要求】',
            r'样本要求[：:]',
            r'标本要求[：:]',
        ],
        SectionType.TEST_METHOD: [
            r'【检验方法】',
            r'检验方法[：:]',
            r'检测方法[：:]',
            r'操作方法[：:]',
        ],
        SectionType.INTERPRETATION: [
            r'【检验结果的解释】',
            r'阳性判断值[：:]',
            r'参考区间[：:]',
            r'结果解释[：:]',
        ],
        SectionType.LIMITATIONS: [
            r'【检验方法的局限性】',
            r'局限性[：:]',
            r'限制[：:]',
        ],
        SectionType.PERFORMANCE: [
            r'【产品性能指标】',
            r'性能指标[：:]',
            r'产品性能[：:]',
        ],
        SectionType.WARNINGS: [
            r'【注意事项】',
            r'注意事项[：:]',
        ],
        SectionType.PRECAUTIONS: [
            r'【警告】',
            r'警告[：:]',
        ],
        SectionType.REFERENCES: [
            r'【参考文献】',
            r'参考文献[：:]',
        ],
        SectionType.MANUFACTURER: [
            r'【生产企业】',
            r'生产企业[：:]',
            r'制造商[：:]',
        ],
        SectionType.REGISTRATION: [
            r'【医疗器械注册证编号】',
            r'注册证编号[：:]',
            r'注册证号[：:]',
        ],
    }
    
    # 章节标题模式（英文）
    EN_SECTION_PATTERNS = {
        SectionType.PRODUCT_NAME: [
            r'\[Product Name\]',
            r'Product Name[：:]',
            r'^Product Name',
        ],
        SectionType.PACKAGING: [
            r'\[Packaging\]',
            r'Packaging Specification[：:]',
        ],
        SectionType.INTENDED_USE: [
            r'\[Intended Use\]',
            r'Intended Use[：:]',
        ],
        SectionType.TEST_PRINCIPLE: [
            r'\[Test Principle\]',
            r'Test Principle[：:]',
        ],
        SectionType.COMPONENTS: [
            r'\[Components\]',
            r'Components[：:]',
        ],
        SectionType.STORAGE: [
            r'\[Storage\]',
            r'Storage Conditions[：:]',
        ],
        SectionType.INSTRUMENT: [
            r'\[Instrument\]',
            r'Applicable Instrument[：:]',
        ],
        SectionType.SAMPLE: [
            r'\[Sample\]',
            r'Sample Requirements[：:]',
        ],
        SectionType.TEST_METHOD: [
            r'\[Test Method\]',
            r'Test Method[：:]',
        ],
        SectionType.INTERPRETATION: [
            r'\[Interpretation\]',
            r'Result Interpretation[：:]',
        ],
        SectionType.LIMITATIONS: [
            r'\[Limitations\]',
            r'Limitations[：:]',
        ],
        SectionType.PERFORMANCE: [
            r'\[Performance\]',
            r'Performance Characteristics[：:]',
        ],
        SectionType.WARNINGS: [
            r'\[Warnings\]',
            r'Precautions[：:]',
        ],
        SectionType.PRECAUTIONS: [
            r'\[Precautions\]',
            r'Warning[：:]',
        ],
        SectionType.REFERENCES: [
            r'\[References\]',
            r'References[：:]',
        ],
        SectionType.MANUFACTURER: [
            r'\[Manufacturer\]',
            r'Manufacturer[：:]',
        ],
        SectionType.REGISTRATION: [
            r'\[Registration\]',
            r'Registration Certificate[：:]',
        ],
    }
    
    def __init__(self):
        self.language = "zh"  # 或 "en"
    
    def parse_pdf(self, pdf_path: str) -> ParsedDocument:
        """
        解析PDF文件
        实际项目中应使用 pdfplumber 或 PyMuPDF
        """
        try:
            import pdfplumber
        except ImportError:
            print("[Warning] pdfplumber未安装，使用文本解析模式")
            print("安装命令: pip install pdfplumber")
            return self._parse_text_fallback(pdf_path)
        
        # 提取文本
        text = self._extract_text_with_pdfplumber(pdf_path)
        
        # 检测语言
        self.language = self._detect_language(text)
        
        # 解析结构
        return self._parse_structure(text)
    
    def parse_text(self, text: str, language: str = "zh") -> ParsedDocument:
        """解析纯文本"""
        self.language = language
        return self._parse_structure(text)
    
    def _extract_text_with_pdfplumber(self, pdf_path: str) -> str:
        """使用pdfplumber提取文本"""
        import pdfplumber
        
        text_parts = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
        
        return "\n".join(text_parts)
    
    def _parse_text_fallback(self, pdf_path: str) -> ParsedDocument:
        """降级方案：尝试读取文本文件"""
        try:
            with open(pdf_path, 'r', encoding='utf-8') as f:
                text = f.read()
            return self._parse_structure(text)
        except:
            raise ValueError(f"无法解析文件: {pdf_path}")
    
    def _detect_language(self, text: str) -> str:
        """检测文档语言"""
        # 简单启发式：中文字符比例
        chinese_chars = len(re.findall(r'[\u4e00-\u9fa5]', text))
        total_chars = len(text)
        
        if total_chars > 0 and chinese_chars / total_chars > 0.3:
            return "zh"
        return "en"
    
    def _parse_structure(self, text: str) -> ParsedDocument:
        """解析文档结构"""
        # 选择对应语言的模式
        patterns = self.CN_SECTION_PATTERNS if self.language == "zh" else self.EN_SECTION_PATTERNS
        
        # 找到所有章节边界
        section_boundaries = []
        
        for section_type, regex_list in patterns.items():
            for pattern in regex_list:
                for match in re.finditer(pattern, text, re.MULTILINE):
                    section_boundaries.append({
                        "start": match.start(),
                        "end": match.end(),
                        "type": section_type,
                        "title": match.group().strip()
                    })
        
        # 按位置排序
        section_boundaries.sort(key=lambda x: x["start"])
        
        # 提取各章节内容
        sections = []
        for i, boundary in enumerate(section_boundaries):
            # 章节内容从当前标题结束到下一个标题开始
            content_start = boundary["end"]
            if i + 1 < len(section_boundaries):
                content_end = section_boundaries[i + 1]["start"]
            else:
                content_end = len(text)
            
            content = text[content_start:content_end].strip()
            
            section = DocumentSection(
                section_type=boundary["type"],
                title=boundary["title"],
                content=content,
                order=i,
                level=1
            )
            sections.append(section)
        
        # 提取元数据
        metadata = self._extract_metadata(text, sections)
        
        # 提取标题（第一个章节或文档开头）
        title = self._extract_title(text, sections)
        
        return ParsedDocument(
            title=title,
            sections=sections,
            metadata=metadata,
            raw_text=text
        )
    
    def _extract_metadata(self, text: str, sections: List[DocumentSection]) -> Dict[str, str]:
        """提取元数据"""
        metadata = {}
        
        # 注册证号
        reg_patterns = [
            r'国械注[准进许]\d{8,10}',
            r'[A-Za-z]+\d{8,10}',
        ]
        for pattern in reg_patterns:
            match = re.search(pattern, text)
            if match:
                metadata["registration_number"] = match.group()
                break
        
        # 有效期
        date_patterns = [
            r'有效期\s*[:：]\s*(\d+)\s*个月',
            r'Shelf Life\s*[:：]\s*(\d+)\s*months',
        ]
        for pattern in date_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                metadata["shelf_life_months"] = match.group(1)
                break
        
        # 储存温度
        temp_patterns = [
            r'(2-8[℃°C])',
            r'(2-8\s*°C)',
        ]
        for pattern in temp_patterns:
            match = re.search(pattern, text)
            if match:
                metadata["storage_temp"] = match.group(1)
                break
        
        return metadata
    
    def _extract_title(self, text: str, sections: List[DocumentSection]) -> str:
        """提取文档标题"""
        # 优先从产品名称章节提取
        for section in sections:
            if section.section_type == SectionType.PRODUCT_NAME:
                # 提取第一行作为标题
                lines = section.content.strip().split('\n')
                if lines:
                    return lines[0].strip()
        
        # 从文档开头提取
        lines = text.strip().split('\n')
        for line in lines[:5]:
            line = line.strip()
            if line and len(line) < 100:
                return line
        
        return "未命名文档"
    
    def export_to_bilingual_format(self, cn_doc: ParsedDocument, 
                                   en_doc: ParsedDocument) -> List[Dict]:
        """
        将中英文文档导出为对齐格式，用于词条提取
        """
        aligned_sections = []
        
        # 按章节类型匹配
        cn_sections = {s.section_type: s for s in cn_doc.sections}
        en_sections = {s.section_type: s for s in en_doc.sections}
        
        for section_type in SectionType:
            if section_type in cn_sections and section_type in en_sections:
                aligned_sections.append({
                    "section_type": section_type.value,
                    "cn_title": cn_sections[section_type].title,
                    "cn_content": cn_sections[section_type].content,
                    "en_title": en_sections[section_type].title,
                    "en_content": en_sections[section_type].content,
                })
        
        return aligned_sections


class DocumentBatchProcessor:
    """文档批量处理器"""
    
    def __init__(self, parser: PDFDocumentParser):
        self.parser = parser
    
    def process_batch(self, file_paths: List[str]) -> List[ParsedDocument]:
        """批量处理文档"""
        results = []
        
        for path in file_paths:
            try:
                doc = self.parser.parse_pdf(path)
                results.append(doc)
                print(f"[OK] 解析成功: {path}")
            except Exception as e:
                print(f"[Error] 解析失败: {path} - {e}")
                results.append(None)
        
        return results
    
    def extract_terminology_from_batch(self, cn_paths: List[str], 
                                       en_paths: List[str],
                                       extractor) -> List:
        """从批量文档中提取术语"""
        all_terms = []
        
        for cn_path, en_path in zip(cn_paths, en_paths):
            try:
                cn_doc = self.parser.parse_pdf(cn_path)
                en_doc = self.parser.parse_pdf(en_path)
                
                # 转换为对齐格式
                aligned = self.parser.export_to_bilingual_format(cn_doc, en_doc)
                
                # 提取术语
                for section in aligned:
                    terms = extractor.extract_from_aligned_docs(
                        section["cn_content"],
                        section["en_content"]
                    )
                    all_terms.extend(terms)
                
                print(f"[OK] 提取完成: {cn_path} <-> {en_path}")
            except Exception as e:
                print(f"[Error] 提取失败: {cn_path} - {e}")
        
        # 去重
        seen = {}
        for term in all_terms:
            key = term.source_cn
            if key not in seen or term.confidence > seen[key].confidence:
                seen[key] = term
        
        return list(seen.values())


# ============ 测试 ============

if __name__ == "__main__":
    parser = PDFDocumentParser()
    
    # 测试文本解析
    sample_text = """【产品名称】
心肌肌钙蛋白I检测试剂盒（化学发光法）

【包装规格】
100人份/盒

【预期用途】
用于体外定量检测人血清或血浆中心肌肌钙蛋白I（cTnI）的含量。

【储存条件及有效期】
2-8℃避光保存，有效期12个月。

【警告】
本试剂盒仅供体外诊断使用。
"""
    
    print("=" * 60)
    print("PDF文档解析器测试")
    print("=" * 60)
    
    doc = parser.parse_text(sample_text, language="zh")
    
    print(f"\n文档标题: {doc.title}")
    print(f"\n元数据: {json.dumps(doc.metadata, ensure_ascii=False)}")
    print(f"\n章节数: {len(doc.sections)}")
    
    print("\n章节列表:")
    for section in doc.sections:
        print(f"  [{section.order}] {section.section_type.value}")
        print(f"      标题: {section.title}")
        print(f"      内容预览: {section.content[:50]}...")
