"""
分析模块 - 执行抖音评论分析工作流程
"""
from typing import List, Dict, Any

from data_loader import (
    load_douyin_data,
    validate_data_structure,
    load_cached_data,
    load_live_data,
    transform_scraper_result
)
from sentiment_analyzer import SentimentAnalyzer


class NegativeFeedbackCategory:
    def __init__(self, name: str, percentage: str, issues: List[Dict[str, str]]):
        self.name = name
        self.percentage = percentage
        self.issues = issues


def analyze_sentiment(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    分析情感数据并返回结构化结果

    Args:
        data: 加载的数据字典

    Returns:
        包含情感分析结果的字典
    """
    sentiment = data['sentiment_analysis']
    return {
        'positive_ratio': sentiment['positive_ratio'],
        'negative_ratio': sentiment['negative_ratio'],
        'positive_points': [
            {'point': point, 'description': ''}
            for point in sentiment['positive_points']
        ],
        'negative_points': [
            {'point': point, 'description': ''}
            for point in sentiment['negative_points']
        ]
    }


def categorize_negative_feedback(comments: List[Dict[str, Any]] = None) -> List:
    """
    基于评论数据生成负面反馈分类，无评论时回退到硬编码兜底
    """
    if comments:
        analyzer = SentimentAnalyzer()
        raw_cats = analyzer.categorize_negative_from_comments(comments)
        result = []
        for c in raw_cats:
            cat = NegativeFeedbackCategory(
                name=c['name'],
                percentage=c['percentage'],
                issues=c['issues'],
            )
            result.append(cat)
        return result
    # Fallback: hardcoded
    analyzer = SentimentAnalyzer()
    raw_cats = analyzer._default_negative_categories()
    result = []
    for c in raw_cats:
        result.append(NegativeFeedbackCategory(
            name=c['name'],
            percentage=c['percentage'],
            issues=c['issues'],
        ))
    return result


def generate_reader_demographics(comments: List[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    """
    基于评论推断读者画像，无评论时回退到硬编码兜底
    """
    if comments:
        analyzer = SentimentAnalyzer()
        return analyzer.derive_demographics_from_comments(comments)
    analyzer = SentimentAnalyzer()
    return analyzer._default_demographics()


def analyze_trend_data(comments: List[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    """
    基于评论时间推断口碑趋势，无时间数据时回退到硬编码兜底
    """
    if not comments:
        return [
            {'时期': '连载期 (2022-2024)', '口碑状态': '★★★★★', '主要特征': '热度飙升，番茄总阅读榜 TOP1'},
            {'时期': '完结初期 (2024.11-2025.03)', '口碑状态': '★★★★☆', '主要特征': '完结圆满，追读破 600 万'},
            {'时期': '抄袭争议期 (2025.04-2025.09)', '口碑状态': '★★★☆☆', '主要特征': '舆论风波，口碑分化'},
            {'时期': '影视化期 (2025.10 至今)', '口碑状态': '★★★★☆', '主要特征': '改编成功，热度回升'},
        ]

    # Try to derive sentiment trend from comment timestamps
    timed_comments = []
    for c in comments:
        post_time = c.get('post_time', '') or ''
        sentiment_score = None
        # SnowNLP-based quick score
        try:
            from snownlp import SnowNLP
            content = c.get('content', '')
            if content:
                sentiment_score = SnowNLP(content).sentiments
        except Exception:
            content = c.get('content', '')
            if content:
                sa = SentimentAnalyzer()
                sentiment_score = sa.analyze_single(content)['score']

        if sentiment_score is not None and post_time:
            timed_comments.append((post_time, sentiment_score))

    if len(timed_comments) < 4:
        return _default_trend_data()

    # Sort by time and split into 4 quartiles
    timed_comments.sort(key=lambda x: x[0])
    n = len(timed_comments)
    chunks = [
        timed_comments[:n // 4],
        timed_comments[n // 4: n // 2],
        timed_comments[n // 2: 3 * n // 4],
        timed_comments[3 * n // 4:],
    ]

    period_labels = ['早期', '发展期', '高峰期', '近期']
    trend = []
    for label, chunk in zip(period_labels, chunks):
        if not chunk:
            continue
        avg_score = sum(s for _, s in chunk) / len(chunk)
        if avg_score >= 0.7:
            stars = '★★★★★'
            desc = '口碑优秀，正面反馈占主导'
        elif avg_score >= 0.55:
            stars = '★★★★☆'
            desc = '整体正面，存在部分争议'
        elif avg_score >= 0.4:
            stars = '★★★☆☆'
            desc = '口碑分化，正面负面并存'
        else:
            stars = '★★☆☆☆'
            desc = '负面评价较多，需关注改进'
        trend.append({
            '时期': label,
            '口碑状态': stars,
            '主要特征': desc,
        })

    return trend if trend else _default_trend_data()


def _default_trend_data() -> List[Dict[str, str]]:
    return [
        {'时期': '连载期 (2022-2024)', '口碑状态': '★★★★★', '主要特征': '热度飙升，番茄总阅读榜 TOP1'},
        {'时期': '完结初期 (2024.11-2025.03)', '口碑状态': '★★★★☆', '主要特征': '完结圆满，追读破 600 万'},
        {'时期': '抄袭争议期 (2025.04-2025.09)', '口碑状态': '★★★☆☆', '主要特征': '舆论风波，口碑分化'},
        {'时期': '影视化期 (2025.10 至今)', '口碑状态': '★★★★☆', '主要特征': '改编成功，热度回升'},
    ]


def main_analysis_workflow(
    data_file: str = 'data/sample.json',
    use_live: bool = False,
    account: str = "铁铁的书架",
    book: str = "十日终焉",
    max_videos: int = 10,
    max_comments_per_video: int = 50,
    use_cache: bool = True
) -> Dict[str, Any]:
    """执行完整的分析工作流程"""
    if use_live:
        print(f"正在从抖音爬取数据...")
        print(f"  账号：{account}")
        print(f"  书籍：{book}")
        print(f"  最多视频数：{max_videos}")
        print(f"  每视频最多评论数：{max_comments_per_video}")

        scraper_result = load_live_data(
            account=account,
            book=book,
            max_videos=max_videos,
            max_comments_per_video=max_comments_per_video,
            use_cache=use_cache
        )
        data = transform_scraper_result(scraper_result, book_title=book)
        print(f"数据爬取并完成情感分析")
    else:
        print(f"从文件加载数据：{data_file}")
        data = load_douyin_data(data_file)
        validate_data_structure(data)

    raw_comments = data.get('_raw_comments', [])

    # 动态生成需要评论数据的部分（无评论时回退到硬编码）
    negative_categories = categorize_negative_feedback(raw_comments if raw_comments else None)
    reader_demographics = generate_reader_demographics(raw_comments if raw_comments else None)
    trend_data = analyze_trend_data(raw_comments if raw_comments else None)

    # 从评论中提取话题分布（报告第8节）
    comment_topics = _derive_comment_topics(raw_comments)

    return {
        'basic_info': data['basic_info'],
        'platform_ratings': data['platform_ratings'],
        'comment_estimates': data['comment_estimates'],
        'sentiment': analyze_sentiment(data),
        'negative_categories': negative_categories,
        'reader_demographics': reader_demographics,
        'trend_data': trend_data,
        'comment_topics': comment_topics,
        '_source': 'live' if use_live else 'file',
        '_raw_comments': raw_comments
    }


def _derive_comment_topics(comments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """从评论中提取话题分布，兜底使用默认值"""
    if not comments:
        return _default_comment_topics()
    analyzer = SentimentAnalyzer()
    return analyzer.extract_comment_topics(comments)


def _default_comment_topics() -> List[Dict[str, Any]]:
    return [
        {'topic': '开箱展示', 'percentage': '40', 'examples': []},
        {'topic': '剧情讨论', 'percentage': '30', 'examples': []},
        {'topic': '影视化期待', 'percentage': '20', 'examples': []},
        {'topic': '其他互动', 'percentage': '10', 'examples': []},
    ]
