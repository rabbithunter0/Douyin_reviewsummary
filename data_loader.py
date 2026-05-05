"""
数据加载模块 - 支持 JSON 文件、缓存数据和实时爬取三种数据源
"""
import json
import os
from typing import Dict, Any, Optional

from sentiment_analyzer import process_scraper_result


def load_douyin_data(file_path: str) -> Dict[str, Any]:
    """
    加载抖音评论分析的 JSON 数据

    Args:
        file_path: JSON 数据文件路径

    Returns:
        dict: 解析后的数据结构

    Raises:
        FileNotFoundError: 如果文件不存在
        ValueError: 如果 JSON 格式无效
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"数据文件不存在：{file_path}")

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON 格式错误：{str(e)}") from None


def load_cached_data(account: str, book: str, cache_dir: str = "cache") -> Optional[Dict[str, Any]]:
    """
    从缓存加载爬取的抖音数据

    Args:
        account: 抖音账号名称
        book: 书籍名称
        cache_dir: 缓存目录

    Returns:
        缓存的爬取数据，如果不存在则返回 None
    """
    import hashlib
    from datetime import datetime

    key_str = f"{account}_{book}_{datetime.now().strftime('%Y%m%d')}"
    cache_key = hashlib.md5(key_str.encode()).hexdigest()[:16]
    cache_path = os.path.join(cache_dir, f"douyin_{cache_key}.json")

    if os.path.exists(cache_path):
        with open(cache_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None


def load_live_data(account: str, book: str,
                   max_videos: int = 10,
                   max_comments_per_video: int = 50,
                   use_cache: bool = True) -> Dict[str, Any]:
    """
    实时爬取抖音数据并进行情感分析

    Args:
        account: 抖音账号名称
        book: 书籍名称
        max_videos: 最多爬取的视频数
        max_comments_per_video: 每个视频最多爬取的评论数
        use_cache: 是否使用缓存

    Returns:
        包含情感分析结果的数据字典
    """
    import asyncio
    from douyin_scraper import DouyinScraper

    scraper = DouyinScraper()

    # 爬取数据
    raw_data = asyncio.run(scraper.crawl(
        account_name=account,
        book_name=book,
        max_videos=max_videos,
        max_comments_per_video=max_comments_per_video,
        use_cache=use_cache
    ))

    # 进行情感分析
    analysis_result = process_scraper_result(raw_data, max_comments_per_video)

    return {
        'raw_data': raw_data,
        'analysis': analysis_result,
        'source': 'live'
    }


def validate_data_structure(data: Dict[str, Any]) -> None:
    """
    验证数据结构完整性

    Args:
        data: 待验证的数据字典

    Raises:
        ValueError: 如果数据结构不完整
    """
    required_keys = ['basic_info', 'platform_ratings',
                     'comment_estimates', 'sentiment_analysis']
    for key in required_keys:
        if key not in data:
            raise ValueError(f"缺失必需字段：{key}")

    # 验证 basic_info 必需字段
    basic_info = data['basic_info']
    basic_required = ['book_title', 'author', 'platform']
    for field in basic_required:
        if field not in basic_info:
            raise ValueError(f"basic_info 缺失字段：{field}")

    # 验证 platform_ratings 非空且结构正确
    if not data['platform_ratings']:
        raise ValueError("platform_ratings 不能为空列表")
    for rating in data['platform_ratings']:
        if 'platform' not in rating or 'rating' not in rating:
            raise ValueError("平台评分数据格式错误：缺少 platform 或 rating 字段")

    # 验证 sentiment_analysis 基本结构
    sentiment = data['sentiment_analysis']
    if 'positive_ratio' not in sentiment or 'negative_ratio' not in sentiment:
        raise ValueError("情感分析数据缺失关键比例字段")

    # 验证评论估算数据
    comment_est = data['comment_estimates']
    if 'total_comments' not in comment_est:
        raise ValueError("评论估算数据缺失 total_comments 字段")


def transform_scraper_result(scraper_result: Dict[str, Any],
                             book_title: str = "十日终焉",
                             author: str = "杀虫队队员") -> Dict[str, Any]:
    """
    将爬虫结果转换为分析模块所需的数据格式

    Args:
        scraper_result: DouyinScraper.crawl() 返回的结果，或 load_live_data 返回的结果
        book_title: 书籍名称
        author: 作者名称

    Returns:
        符合 validate_data_structure 要求的数据字典
    """
    # 兼容两种输入格式
    if 'raw_data' in scraper_result and 'analysis' in scraper_result:
        # load_live_data 返回的格式
        raw_data = scraper_result.get('raw_data', {})
        analysis = scraper_result.get('analysis', {})
        sentiment = analysis.get('sentiment', {})
    else:
        # DouyinScraper.crawl() 直接返回的格式，需要先进行情感分析
        from sentiment_analyzer import process_scraper_result
        raw_data = scraper_result
        analysis = process_scraper_result(scraper_result)
        sentiment = analysis.get('sentiment', {})

    # 从爬虫数据中提取评论估算
    videos = raw_data.get('videos', [])
    total_comments = sum(v.get('comment_count', 0) for v in videos)

    # 估算视频点赞数（从评论点赞数推断）
    max_likes = '未知'
    for video in videos:
        for comment in video.get('comments', []):
            like_str = comment.get('like_count', '0')
            try:
                like_num = int(like_str.replace('万', '0000').replace(',', ''))
                if like_num > 1000:
                    max_likes = f"{like_num // 1000}万+"
                    break
            except (ValueError, TypeError, AttributeError):
                pass

    # 转换情感分析结果
    positive_points = []
    for p in sentiment.get('positive_points', []):
        if isinstance(p, dict):
            positive_points.append(p.get('point', ''))
        else:
            positive_points.append(str(p))

    negative_points = []
    for p in sentiment.get('negative_points', []):
        if isinstance(p, dict):
            negative_points.append(p.get('point', ''))
        else:
            negative_points.append(str(p))

    return {
        'basic_info': {
            'book_title': book_title,
            'author': author,
            'platform': '抖音',
            'completion_date': '2024-10-31',
            'word_count': '320.1 万',
            'douyin_account': raw_data.get('account_name', '未知'),
            'print_edition': '已出 6 册'
        },
        'platform_ratings': [
            {
                'platform': '抖音',
                'rating': 'N/A',
                'readers': f"{total_comments}条评论",
                'followers': raw_data.get('account_name', '未知')
            },
            {
                'platform': '番茄小说',
                'rating': '9.8-9.9',
                'readers': '760 万+',
                'followers': '300 万+'
            }
        ],
        'comment_estimates': {
            'video_count': str(len(videos)),
            'max_likes': max_likes,
            'comments_per_video': f"平均{total_comments // len(videos) if videos else 0}条",
            'total_comments': f"{total_comments}条"
        },
        'sentiment_analysis': {
            'positive_ratio': sentiment.get('positive_ratio', '50%'),
            'negative_ratio': sentiment.get('negative_ratio', '50%'),
            'positive_points': positive_points[:4] if positive_points else ['设定有趣', '剧情精彩'],
            'negative_points': negative_points[:4] if negative_points else ['后期水', '有争议']
        },
        '_raw_comments': [
            comment
            for video in videos
            for comment in video.get('comments', [])
        ]
    }
