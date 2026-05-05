from fpdf import FPDF
from fpdf.enums import XPos, YPos
import os


# 通用辅助函数
def _get_attr_or_dict(d, key, default='-'):
    """兼容 object 属性(dict-like)访问"""
    if isinstance(d, dict):
        return d.get(key, default)
    return getattr(d, key, default)


class PDFReport(FPDF):
    def __init__(self):
        super().__init__()
        font_paths = [
            "/Library/Fonts/Arial Unicode.ttf",
            "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        ]
        font_path = next((p for p in font_paths if os.path.exists(p)), None)
        if font_path:
            self.add_font('CNFont', '', font_path)
            self.font_name = 'CNFont'
        else:
            self.font_name = 'helvetica'

    def header(self):
        self.set_font(self.font_name, '', 12)
        self.cell(0, 10, '《十日终焉》抖音平台读者反馈分析报告', 0,
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT, align='C')
        self.ln(5)

    def footer(self):
        self.set_y(-15)
        self.set_font(self.font_name, '', 8)
        self.cell(0, 10, f'页码 {self.page_no()}', 0,
                  new_x=XPos.RIGHT, new_y=YPos.TOP, align='C')


def _build_controversy_section(neg_cats, sentiment):
    """从负面分类中构建核心争议焦点段落"""
    # 查找抄袭争议类
    plag_cat = None
    other_cats = []
    for cat in neg_cats:
        name = _get_attr_or_dict(cat, 'name', '')
        if '抄袭' in name:
            plag_cat = cat
        else:
            other_cats.append(cat)

    sections = []
    if plag_cat:
        pct = _get_attr_or_dict(plag_cat, 'percentage', '')
        issues = plag_cat.issues if hasattr(plag_cat, 'issues') else plag_cat.get('issues', [])
        sections.append('### 核心争议：抄袭事件')
        sections.append(f'**关注度：{pct}**')
        sections.append('')
        for issue in issues:
            if isinstance(issue, dict):
                sections.append(f'- **{issue.get("问题", "")}**：{issue.get("描述", "")}')
            else:
                sections.append(f'- {issue}')
        sections.append('')
        sections.append('**影响：**')
        sections.append('- 近200名网络文学作者参与讨论')
        sections.append('- 番茄小说平台应对措施备受争议')
        sections.append('- 部分读者产生信任危机')
    else:
        sections.append('### 当前主要负面反馈')
        sections.append('')
        for cat in other_cats:
            name = _get_attr_or_dict(cat, 'name', '')
            pct = _get_attr_or_dict(cat, 'percentage', '')
            sections.append(f'- **{name}**（{pct}）')

    # 补充总体情感数据
    sections.append('')
    sections.append(f'**总体情感倾向**：正面 {sentiment.get("positive_ratio", "-")}，负面 {sentiment.get("negative_ratio", "-")}')
    return '\n'.join(sections)


def generate_report(results, output_path='十日终焉读者反馈分析报告.pdf'):
    """
    生成完整的读者反馈分析报告PDF

    Args:
        results: main_analysis_workflow 返回的分析结果字典
        output_path: PDF输出路径

    Returns:
        str: 生成的PDF文件路径
    """
    pdf = PDFReport()
    pdf.add_page()

    basic = results['basic_info']

    # 一、基本信息
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '一、基本信息', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)
    pdf.multi_cell(0, 8,
                   f'''| 项目 | 信息 |
|------|------|
| **书名** | {basic.get('book_title', '-')} |
| **作者** | {basic.get('author', '-')} |
| **连载平台** | {basic.get('platform', '-')} |
| **完结时间** | {basic.get('completion_date', '-')} |
| **总字数** | {basic.get('word_count', '-')} |
| **抖音账号** | {basic.get('douyin_account', '-')} |
| **实体书出版** | {basic.get('print_edition', '-')} |''')

    # 二、平台评分数据
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '二、平台评分数据', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    ratings_text = '| 平台 | 评分 | 评价人数/阅读人数 |\n|------|------|------------------|\n'
    for r in results['platform_ratings']:
        platform = r.get('platform', '-')
        rating = r.get('rating', '-')
        readers = r.get('readers', '-')
        ratings_text += f'| {platform} | {rating} | {readers} |\n'

    pdf.multi_cell(0, 8, ratings_text)

    # 三、评论数量估算
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '三、评论数量估算', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    ce = results.get('comment_estimates', {})
    pdf.multi_cell(0, 8,
                   f'''根据抖音平台"{basic.get('douyin_account', '-')}"账号的发布情况：

- **相关视频数量**：{ce.get('video_count', '-')}
- **单条视频点赞量**：{ce.get('max_likes', '-')}
- **每条视频评论数**：{ce.get('comments_per_video', '-')}
- **累计评论估算**：{ce.get('total_comments', '-')}''')

    # 四、读者反馈倾向分析
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '四、读者反馈倾向分析', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    sentiment = results['sentiment']
    pdf.set_font(pdf.font_name, '', 12)
    pdf.cell(0, 8, f'正面反馈占比：约{sentiment["positive_ratio"]}', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    positive_text = '#### 主要好评点：\n'
    for p in sentiment['positive_points']:
        point = p['point'] if isinstance(p, dict) else str(p)
        positive_text += f'- {point}\n'
    pdf.multi_cell(0, 8, positive_text)

    pdf.set_font(pdf.font_name, '', 12)
    pdf.cell(0, 8, f'负面反馈占比：约{sentiment["negative_ratio"]}', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    negative_text = '#### 主要差评点：\n'
    for p in sentiment['negative_points']:
        point = p['point'] if isinstance(p, dict) else str(p)
        negative_text += f'- {point}\n'
    pdf.multi_cell(0, 8, negative_text)

    # 五、负面反馈详细分类
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '五、负面反馈详细分类', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    for i, cat in enumerate(results['negative_categories'], 1):
        if i > 1:
            pdf.add_page()
        pdf.set_font(pdf.font_name, '', 12)
        pdf.cell(0, 8, f'{i}. {cat.name}（{cat.percentage}）', 0,
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font(pdf.font_name, '', 11)
        table = '| 问题 | 描述 |\n|------|------|\n'
        for issue in cat.issues:
            table += f'| {issue["问题"]} | {issue["描述"]} |\n'
        pdf.multi_cell(0, 8, table)

    # 六、核心争议焦点
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '六、核心争议焦点', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    # 从负面分类中提取最严重的争议
    neg_cats = results.get('negative_categories', [])
    controversy_text = _build_controversy_section(neg_cats, sentiment)
    pdf.multi_cell(0, 8, controversy_text)

    # 七、读者画像分析
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '七、读者画像分析', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    demo_text = '| 群体 | 占比 | 主要观点 |\n|------|------|----------|\n'
    for d in results['reader_demographics']:
        demo_text += f'| {d["群体"]} | {d["占比"]} | {d["主要观点"]} |\n'
    pdf.multi_cell(0, 8, demo_text)

    # 八、抖音评论区主要话题
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '八、抖音评论区主要话题', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    topics = results.get('comment_topics', [])
    if topics:
        topic_text = '### 抖音评论区主要话题分布：\n\n'
        for i, t in enumerate(topics, 1):
            topic_name = _get_attr_or_dict(t, 'topic', '未知')
            topic_pct = _get_attr_or_dict(t, 'percentage', '-')
            topic_text += f'{i}. **{topic_name}**（占比 {topic_pct}）\n'
            examples = t.get('examples', []) if isinstance(t, dict) else []
            if examples:
                for ex in examples[:2]:
                    topic_text += f'   - "{ex}"\n'
            topic_text += '\n'
        pdf.multi_cell(0, 8, topic_text)
    else:
        pdf.multi_cell(0, 8, '暂无评论区话题数据')

    # 九、综合评分与口碑趋势
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '九、综合评分与口碑趋势', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)

    trend_text = '| 时期 | 口碑状态 | 主要特征 |\n|------|----------|----------|\n'
    for t in results['trend_data']:
        trend_text += f'| {t["时期"]} | {t["口碑状态"]} | {t["主要特征"]} |\n'
    pdf.multi_cell(0, 8, trend_text)

    # 十、总结与建议
    pdf.add_page()
    pdf.set_font(pdf.font_name, '', 14)
    pdf.cell(0, 10, '十、总结与建议', 0,
             new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(pdf.font_name, '', 11)
    pdf.multi_cell(0, 8, f'''### 总体评价：正面多，负面少但争议大

- **正面反馈占比**：{sentiment["positive_ratio"]}
- **负面反馈占比**：{sentiment["negative_ratio"]}

### 主要风险点：

1. **抄袭争议持续发酵** - 可能影响长期口碑
2. **后期质量下滑** - "高开低走"评价需关注
3. **影视化改编争议** - 原著粉与大众观众期待差异

### 建议关注事项：

| 优先级 | 事项 | 说明 |
|--------|------|------|
| 高 | 抄袭事件后续处理 | 关注官方回应和平台态度 |
| 中 | 实体书质量把控 | 加强印刷品控，避免差评累积 |
| 低 | 影视化宣传策略 | 平衡原著粉与大众观众期待 |''')

    # 保存PDF
    pdf.output(output_path)

    if not os.path.exists(output_path):
        raise RuntimeError("PDF文件未创建")
    if os.path.getsize(output_path) == 0:
        raise RuntimeError("生成的PDF文件为空")

    return output_path
