# Web界面 - 使用Gradio
# 提供词条库管理、翻译任务提交、结果审核界面

import os
import json
import gradio as gr
from typing import List, Dict, Optional
import sys

# 添加当前目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ivd_translator import (
    TerminologyDatabase, TermEntry, TermType, TranslationPipeline,
    TranslationJob, ModelA_Translator, ModelB_Reviewer, ModelC_FinalReviewer
)
from enhanced_extractor import EnhancedTerminologyExtractor, SemanticAligner
from model_clients import ModelClientFactory

# 全局状态
DB_PATH = "terminology_db.json"
db = TerminologyDatabase(DB_PATH)

# 模型配置（实际应从配置文件读取）
MODEL_CONFIGS = {
    "model_a": {"provider": "openai", "model": "gpt-4", "api_key": os.getenv("OPENAI_API_KEY", "")},
    "model_b": {"provider": "anthropic", "model": "claude-3-opus-20240229", "api_key": os.getenv("ANTHROPIC_API_KEY", "")},
    "model_c": {"provider": "openai", "model": "gpt-4", "api_key": os.getenv("OPENAI_API_KEY", "")},
}

# ==================== 词条库管理界面 ====================

def get_terms_list(term_type: str = "全部", verified_only: bool = False, 
                   search_query: str = "") -> List[List]:
    """获取词条列表用于显示"""
    terms = db.get_all_terms()
    
    # 过滤
    if term_type != "全部":
        terms = [t for t in terms if t.term_type.value == term_type]
    
    if verified_only:
        terms = [t for t in terms if t.verified]
    
    if search_query:
        terms = [t for t in terms if search_query in t.source_cn or search_query in t.target_en]
    
    # 转换为表格格式
    result = []
    for t in terms:
        result.append([
            t.term_id[:8],
            t.source_cn,
            t.target_en,
            t.term_type.value,
            f"{t.confidence:.2f}",
            "✓" if t.verified else "✗"
        ])
    
    return result

def add_term(source_cn: str, target_en: str, term_type: str, 
             regulatory_ref: str = "") -> str:
    """添加新词条"""
    if not source_cn or not target_en:
        return "错误：中文原文和英文译文不能为空"
    
    # 检查是否已存在
    if db.get_term_by_cn(source_cn):
        return f"错误：词条 '{source_cn}' 已存在"
    
    entry = TermEntry(
        term_id="",
        source_cn=source_cn,
        target_en=target_en,
        term_type=TermType(term_type),
        confidence=1.0,  # 人工添加的词条置信度为1
        verified=True,
        regulatory_ref=regulatory_ref
    )
    
    db.add_term(entry)
    db.save()
    
    return f"✓ 词条 '{source_cn}' 添加成功"

def delete_term(source_cn: str) -> str:
    """删除词条"""
    term = db.get_term_by_cn(source_cn)
    if not term:
        return f"错误：词条 '{source_cn}' 不存在"
    
    del db.terms[term.term_id]
    del db.cn_index[source_cn]
    db.save()
    
    return f"✓ 词条 '{source_cn}' 已删除"

def import_from_docs(cn_doc: str, en_doc: str, use_enhanced: bool = True) -> str:
    """从对照文档导入词条"""
    if not cn_doc or not en_doc:
        return "错误：请提供中英文文档"
    
    try:
        if use_enhanced:
            extractor = EnhancedTerminologyExtractor(db)
            new_terms = extractor.extract_from_aligned_docs(cn_doc, en_doc)
        else:
            from ivd_translator import TerminologyExtractor
            extractor = TerminologyExtractor(db)
            new_terms = extractor.extract_from_aligned_docs(cn_doc, en_doc)
        
        added_count = 0
        for term in new_terms:
            if not db.get_term_by_cn(term.source_cn):
                db.add_term(term)
                added_count += 1
        
        db.save()
        
        return f"✓ 成功提取并导入 {added_count} 个新词条（共识别 {len(new_terms)} 个）"
    
    except Exception as e:
        return f"错误：{str(e)}"

# ==================== 翻译任务界面 ====================

def create_pipeline_with_real_models() -> Optional[TranslationPipeline]:
    """创建使用真实模型的流水线"""
    try:
        pipeline = TranslationPipeline(db)
        
        # 配置真实模型客户端
        if MODEL_CONFIGS["model_a"]["api_key"]:
            pipeline.model_a = RealModelA_Translator(MODEL_CONFIGS["model_a"])
        
        if MODEL_CONFIGS["model_b"]["api_key"]:
            pipeline.model_b = RealModelB_Reviewer(MODEL_CONFIGS["model_b"])
        
        if MODEL_CONFIGS["model_c"]["api_key"]:
            pipeline.model_c = RealModelC_FinalReviewer(MODEL_CONFIGS["model_c"])
        
        return pipeline
    except Exception as e:
        print(f"[Warning] 无法创建真实模型流水线: {e}")
        return TranslationPipeline(db)

class RealModelA_Translator(ModelA_Translator):
    """使用真实API的模型A"""
    def __init__(self, config: dict):
        super().__init__()
        self.client = ModelClientFactory.create_from_config(config)
        self.model_name = f"{config['provider']}-{config['model']}"
    
    def _call_model(self, prompt: str) -> str:
        response = self.client.chat(
            system_prompt=self.SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.1
        )
        return response.content

class RealModelB_Reviewer(ModelB_Reviewer):
    """使用真实API的模型B"""
    def __init__(self, config: dict):
        super().__init__()
        self.client = ModelClientFactory.create_from_config(config)
        self.model_name = f"{config['provider']}-{config['model']}"
    
    def _call_model(self, prompt: str) -> str:
        response = self.client.chat(
            system_prompt=self.SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.2
        )
        return response.content

class RealModelC_FinalReviewer(ModelC_FinalReviewer):
    """使用真实API的模型C"""
    def __init__(self, config: dict):
        super().__init__()
        self.client = ModelClientFactory.create_from_config(config)
        self.model_name = f"{config['provider']}-{config['model']}"
    
    def _call_model(self, prompt: str) -> str:
        response = self.client.chat(
            system_prompt=self.SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.1
        )
        return response.content

def run_translation(source_text: str, target_lang: str, regulatory_region: str,
                    progress=gr.Progress()) -> tuple:
    """运行翻译任务"""
    if not source_text.strip():
        return "错误：请输入待翻译文本", "", ""
    
    progress(0, desc="初始化...")
    
    try:
        pipeline = create_pipeline_with_real_models()
        
        progress(0.1, desc="Stage 1/3: 初译...")
        job = pipeline.run(source_text, target_lang, regulatory_region)
        
        progress(0.6, desc="Stage 2/3: 准确性校核...")
        # 实际进度由流水线内部更新
        
        progress(0.9, desc="Stage 3/3: 合规性终审...")
        
        progress(1.0, desc="完成")
        
        # 构建结果报告
        report = f"""## 翻译任务报告

**任务ID**: {job.job_id}
**状态**: {job.status}
**目标语言**: {target_lang}
**法规区域**: {regulatory_region}

### 各阶段详情

"""
        for i, result in enumerate(job.results, 1):
            report += f"""**Stage {i}: {result.model_name}**
- 阶段: {result.stage}
- 置信度: {result.confidence:.2f}
- 发现问题: {len(result.issues)} 个
"""
            if result.issues:
                report += f"- 问题列表: {', '.join(result.issues)}\n"
            report += "\n"
        
        # 术语使用统计
        if job.results:
            term_usage = job.results[0].term_usage
            report += f"""### 术语使用统计
- 使用词条数: {len(term_usage)}
"""
        
        return report, job.final_result, json.dumps({
            "job_id": job.job_id,
            "status": job.status,
            "stages": [{"stage": r.stage, "model": r.model_name, "confidence": r.confidence} for r in job.results]
        }, ensure_ascii=False, indent=2)
    
    except Exception as e:
        return f"错误: {str(e)}", "", ""

# ==================== Gradio界面构建 ====================

def create_ui():
    """创建Gradio界面"""
    
    with gr.Blocks(title="IVD Translation Agent") as app:
        gr.themes.Soft()  # 应用主题
        gr.Markdown("""
        # 🏥 IVD医疗器械说明书翻译系统
        
        基于三模型复核机制的专业医疗器械翻译Agent
        """)
        
        with gr.Tabs():
            # ========== 翻译任务标签页 ==========
            with gr.TabItem("📝 翻译任务"):
                with gr.Row():
                    with gr.Column(scale=2):
                        source_input = gr.Textbox(
                            label="待翻译文本（中文）",
                            placeholder="请输入IVD说明书内容...",
                            lines=15
                        )
                        
                        with gr.Row():
                            target_lang = gr.Dropdown(
                                choices=["en", "es", "fr", "de", "ja"],
                                value="en",
                                label="目标语言"
                            )
                            regulatory_region = gr.Dropdown(
                                choices=["CE", "FDA", "NMPA"],
                                value="CE",
                                label="法规区域"
                            )
                        
                        translate_btn = gr.Button("🚀 开始翻译", variant="primary")
                    
                    with gr.Column(scale=2):
                        report_output = gr.Markdown(label="翻译报告")
                        translation_output = gr.Textbox(
                            label="最终译文",
                            lines=10
                        )
                        json_output = gr.JSON(label="详细数据")
                
                # 示例
                gr.Examples(
                    examples=[
                        ["""【产品名称】
心肌肌钙蛋白I检测试剂盒（化学发光法）

【储存条件】
2-8℃避光保存，有效期12个月。""", "en", "CE"],
                        ["""【警告】
本试剂盒仅供体外诊断使用。
请严格按照说明书操作。""", "en", "FDA"],
                    ],
                    inputs=[source_input, target_lang, regulatory_region]
                )
                
                translate_btn.click(
                    fn=run_translation,
                    inputs=[source_input, target_lang, regulatory_region],
                    outputs=[report_output, translation_output, json_output]
                )
            
            # ========== 词条库管理标签页 ==========
            with gr.TabItem("📚 词条库管理"):
                with gr.Tabs():
                    # 词条列表
                    with gr.TabItem("词条列表"):
                        with gr.Row():
                            filter_type = gr.Dropdown(
                                choices=["全部"] + [t.value for t in TermType],
                                value="全部",
                                label="术语类型"
                            )
                            verified_only = gr.Checkbox(
                                label="仅显示已确认词条",
                                value=False
                            )
                            search_query = gr.Textbox(
                                label="搜索",
                                placeholder="输入中文或英文关键词..."
                            )
                            refresh_btn = gr.Button("🔄 刷新")
                        
                        terms_table = gr.Dataframe(
                            headers=["ID", "中文", "英文", "类型", "置信度", "已确认"],
                            label="词条列表",
                            interactive=False
                        )
                        
                        def refresh_terms(term_type, verified_only, search_query):
                            return get_terms_list(term_type, verified_only, search_query)
                        
                        refresh_btn.click(
                            fn=refresh_terms,
                            inputs=[filter_type, verified_only, search_query],
                            outputs=terms_table
                        )
                        
                        # 初始加载
                        app.load(
                            fn=lambda: get_terms_list(),
                            outputs=terms_table
                        )
                    
                    # 添加词条
                    with gr.TabItem("添加词条"):
                        with gr.Row():
                            with gr.Column():
                                new_cn = gr.Textbox(label="中文原文 *", lines=2)
                                new_en = gr.Textbox(label="英文译文 *", lines=2)
                                new_type = gr.Dropdown(
                                    choices=[t.value for t in TermType],
                                    label="术语类型 *"
                                )
                                new_ref = gr.Textbox(label="法规参考", lines=1)
                                add_btn = gr.Button("➕ 添加词条", variant="primary")
                                add_result = gr.Textbox(label="结果", interactive=False)
                            
                            with gr.Column():
                                gr.Markdown("""
                                ### 添加说明
                                
                                - **中文原文**: 术语的中文表达
                                - **英文译文**: 术语的标准英文翻译
                                - **术语类型**: 选择最匹配的分类
                                - **法规参考**: 可选，填写相关法规条款
                                
                                人工添加的词条置信度为1.0，自动标记为已确认。
                                """)
                        
                        add_btn.click(
                            fn=add_term,
                            inputs=[new_cn, new_en, new_type, new_ref],
                            outputs=add_result
                        )
                    
                    # 从文档导入
                    with gr.TabItem("从文档导入"):
                        with gr.Row():
                            with gr.Column():
                                import_cn = gr.Textbox(
                                    label="中文文档",
                                    placeholder="粘贴中文说明书内容...",
                                    lines=10
                                )
                            with gr.Column():
                                import_en = gr.Textbox(
                                    label="英文文档",
                                    placeholder="粘贴英文说明书内容...",
                                    lines=10
                                )
                        
                        use_enhanced = gr.Checkbox(
                            label="使用增强提取算法（需要sentence-transformers）",
                            value=True
                        )
                        import_btn = gr.Button("📥 提取并导入词条", variant="primary")
                        import_result = gr.Textbox(label="导入结果", interactive=False)
                        
                        import_btn.click(
                            fn=import_from_docs,
                            inputs=[import_cn, import_en, use_enhanced],
                            outputs=import_result
                        )
                        
                        gr.Markdown("""
                        ### 导入说明
                        
                        1. 准备中英文对照的说明书文档
                        2. 将内容分别粘贴到左右文本框
                        3. 系统会自动对齐段落并提取术语对
                        4. 提取的词条会经过置信度评估，高置信度词条自动入库
                        
                        **提示**: 文档段落对齐越准确，提取效果越好
                        """)
            
            # ========== 系统设置标签页 ==========
            with gr.TabItem("⚙️ 系统设置"):
                gr.Markdown("""
                ### 模型配置
                
                当前配置（从环境变量读取）：
                """)
                
                model_status = gr.JSON(
                    value={
                        "模型A (初译)": {
                            "提供商": MODEL_CONFIGS["model_a"]["provider"],
                            "模型": MODEL_CONFIGS["model_a"]["model"],
                            "API密钥": "✓ 已配置" if MODEL_CONFIGS["model_a"]["api_key"] else "✗ 未配置"
                        },
                        "模型B (校核)": {
                            "提供商": MODEL_CONFIGS["model_b"]["provider"],
                            "模型": MODEL_CONFIGS["model_b"]["model"],
                            "API密钥": "✓ 已配置" if MODEL_CONFIGS["model_b"]["api_key"] else "✗ 未配置"
                        },
                        "模型C (终审)": {
                            "提供商": MODEL_CONFIGS["model_c"]["provider"],
                            "模型": MODEL_CONFIGS["model_c"]["model"],
                            "API密钥": "✓ 已配置" if MODEL_CONFIGS["model_c"]["api_key"] else "✗ 未配置"
                        }
                    },
                    label="模型状态"
                )
                
                gr.Markdown("""
                ### 配置说明
                
                请设置以下环境变量：
                
                ```bash
                export OPENAI_API_KEY="sk-..."
                export ANTHROPIC_API_KEY="sk-ant-..."
                ```
                
                或使用 `.env` 文件配置。
                """)
                
                gr.Markdown(f"""
                ### 词条库统计
                
                - 词条总数: {len(db.get_all_terms())}
                - 已确认词条: {len([t for t in db.get_all_terms() if t.verified])}
                - 词条库文件: {DB_PATH}
                """)
    
    return app

# ==================== 启动 ====================

def main():
    """主入口"""
    print("=" * 60)
    print("IVD Translation Agent - Web界面")
    print("=" * 60)
    print(f"词条库: {len(db.get_all_terms())} 条术语")
    print(f"模型A: {MODEL_CONFIGS['model_a']['provider']} ({'已配置' if MODEL_CONFIGS['model_a']['api_key'] else '未配置'})")
    print(f"模型B: {MODEL_CONFIGS['model_b']['provider']} ({'已配置' if MODEL_CONFIGS['model_b']['api_key'] else '未配置'})")
    print(f"模型C: {MODEL_CONFIGS['model_c']['provider']} ({'已配置' if MODEL_CONFIGS['model_c']['api_key'] else '未配置'})")
    print("=" * 60)
    
    app = create_ui()
    app.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        show_error=True
    )

if __name__ == "__main__":
    main()
