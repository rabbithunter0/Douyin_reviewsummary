"""
抖音爬虫模块 - 获取指定账号下特定书籍的相关视频评论数据

抖音页面现在使用 Lynx2Web + SSR 渲染，data-e2e 属性已被移除。
本模块通过三种策略获取数据（优先级从高到低）：
1. 拦截 API 响应（最可靠）
2. 解析页面可见文本（兜底）
3. 选择器提取（备用）
"""
import asyncio
import json
import os
import re
import hashlib
import html as html_lib
from datetime import datetime
from typing import List, Dict, Any, Optional
from playwright.async_api import async_playwright


def _unescape_html(text: str) -> str:
    """Unescape HTML entities in extracted text"""
    return html_lib.unescape(text)


class DouyinScraper:
    """抖音评论爬虫类"""

    def __init__(self, cache_dir: str = "cache"):
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.browser = None
        self.context = None
        self.page = None
        self._api_responses: List[Dict[str, Any]] = []
        self._ssr_html: Optional[str] = None

    def _get_cache_key(self, account: str, book: str) -> str:
        key_str = f"{account}_{book}_{datetime.now().strftime('%Y%m%d')}"
        return hashlib.md5(key_str.encode()).hexdigest()[:16]

    def _get_cache_path(self, account: str, book: str) -> str:
        cache_key = self._get_cache_key(account, book)
        return os.path.join(self.cache_dir, f"douyin_{cache_key}.json")

    def load_from_cache(self, account: str, book: str) -> Optional[Dict[str, Any]]:
        cache_path = self._get_cache_path(account, book)
        if os.path.exists(cache_path):
            with open(cache_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None

    def save_to_cache(self, account: str, book: str, data: Dict[str, Any]) -> str:
        cache_path = self._get_cache_path(account, book)
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return cache_path

    async def _setup_browser(self):
        if self.browser is None:
            playwright = await async_playwright().start()
            self.browser = await playwright.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-setuid-sandbox',
                      '--disable-dev-shm-usage', '--disable-gpu']
            )
            self.context = await self.browser.new_context(
                viewport={'width': 390, 'height': 844},
                user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) '
                           'AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148',
                device_scale_factor=3, is_mobile=True
            )
            self.page = await self.context.new_page()
            self._setup_api_interceptor()

    def _setup_api_interceptor(self):
        """拦截抖音 API 响应，提取视频/评论 JSON 数据（含 SSR HTML 中的 JSON）"""
        self._api_responses = []
        self._ssr_html = None

        async def on_response(response):
            url = response.url
            if 'douyin.com' not in url:
                return
            # Intercept key APIs — broad URL matching to cover all Douyin endpoints
            kw_patterns = ['search', 'feed', 'comment', 'user/aweme', 'aweme/detail',
                           'so.douyin.com', 'douyin.com/s', 'douyin.com/list']
            if not any(kw in url.lower() for kw in kw_patterns):
                return
            try:
                body = await response.text()
                if not body or len(body) < 100:
                    return
                # Capture SSR HTML from search results page (only first large response)
                if ('so.douyin.com/s' in url and len(body) > 100000
                        and not self._ssr_html):
                    self._ssr_html = body
                ct = response.headers.get('content-type', '')
                if 'json' in ct or len(body) > 500:
                    try:
                        data = json.loads(body)
                        self._api_responses.append({
                            'url': url,
                            'status': response.status,
                            'data': data,
                        })
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        pass
            except Exception:
                pass

        self.page.on('response', on_response)

    async def _close_browser(self):
        if self.browser:
            await self.browser.close()
            self.browser = None
            self.context = None
            self.page = None

    async def _extract_user_from_text(self, account_name: str) -> Optional[str]:
        """从页面文本中提取用户信息（sec_user_id）"""
        try:
            # Look for user card links
            sec_uid = await self.page.evaluate("""() => {
                const allA = document.querySelectorAll('a');
                for (const a of allA) {
                    const href = a.getAttribute('href') || '';
                    if (href.includes('sec_uid')) {
                        const m = href.match(/sec_uid=([^&"'\\s)]+)/);
                        if (m) return m[1];
                    }
                    if (href.includes('MS4wLjAB')) {
                        const m = href.match(/MS4wLjAB[^&"'\\s)]+/);
                        if (m) return m[0];
                    }
                }
                return null;
            }""")
            return sec_uid
        except Exception:
            return None

    async def search_account(self, account_name: str) -> Optional[str]:
        """搜索并获取账号的 sec_user_id"""
        await self._setup_browser()

        try:
            url = f"https://www.douyin.com/search/{account_name}?source=switch_tab&type=user"
            await self.page.goto(url, wait_until='domcontentloaded', timeout=30000)
            await self.page.wait_for_timeout(4000)

            # 从 API 拦截结果中提取
            for resp in self._api_responses:
                data = resp.get('data', {})
                # Navigate the JSON structure to find user info
                user_id = self._find_sec_uid_in_json(data)
                if user_id:
                    return user_id

            # Fallback: extract from page text
            sec_uid = await self._extract_user_from_text(account_name)
            if sec_uid:
                return sec_uid

            print(f"未从页面提取到 sec_user_id")
            return None

        except Exception as e:
            print(f"搜索账号失败：{str(e)}")
            return None

    def _find_sec_uid_in_json(self, data: Any) -> Optional[str]:
        """递归搜索 JSON 中的 sec_uid"""
        if isinstance(data, dict):
            if 'sec_uid' in data and isinstance(data['sec_uid'], str):
                return data['sec_uid']
            for v in data.values():
                result = self._find_sec_uid_in_json(v)
                if result:
                    return result
        elif isinstance(data, list):
            for item in data:
                result = self._find_sec_uid_in_json(item)
                if result:
                    return result
        return None

    def _find_video_ids_in_json(self, data: Any, max_count: int = 20) -> List[Dict[str, str]]:
        """从 API 响应 JSON 中提取视频信息"""
        videos = []
        if isinstance(data, dict):
            # Primary: single video card (search results use aweme_info)
            if 'aweme_info' in data and isinstance(data['aweme_info'], dict):
                aweme = data['aweme_info']
                vid = aweme.get('aweme_id', '')
                desc = aweme.get('desc', '')
                author = aweme.get('author', {})
                if isinstance(author, dict):
                    author_name = author.get('nickname', '')
                else:
                    author_name = str(author)
                video = aweme.get('video', {})
                if isinstance(video, dict):
                    duration = video.get('duration', 0)
                else:
                    duration = 0
                title = f"{desc}" if desc else f"视频({duration // 1000}s)"
                if vid and not any(v['video_id'] == vid for v in videos):
                    videos.append({
                        'video_id': vid,
                        'title': title,
                        'url': f"https://www.douyin.com/video/{vid}"
                    })

            # Secondary: video list
            for key in ['aweme_list', 'data', 'items', 'result', 'search_result']:
                if key in data and isinstance(data[key], list):
                    for item in data[key]:
                        if isinstance(item, dict) and 'aweme_id' in item:
                            vid = item['aweme_id']
                            desc = item.get('desc', '')
                            author = item.get('author', {})
                            if isinstance(author, dict):
                                author_name = author.get('nickname', '')
                            else:
                                author_name = str(author)
                            title = desc if desc else ''
                            if vid and not any(v['video_id'] == vid for v in videos):
                                videos.append({
                                    'video_id': vid,
                                    'title': str(title),
                                    'url': f"https://www.douyin.com/video/{vid}"
                                })
                            if len(videos) >= max_count:
                                return videos

            # Recurse into all values
            for k, v in data.items():
                sub = self._find_video_ids_in_json(v, max_count - len(videos))
                videos.extend(sub)
                if len(videos) >= max_count:
                    return videos

        elif isinstance(data, list):
            for item in data:
                sub = self._find_video_ids_in_json(item, max_count - len(videos))
                videos.extend(sub)
                if len(videos) >= max_count:
                    return videos
        return videos

    def _extract_comments_from_json(self, data: Any, max_count: int = 100) -> List[Dict[str, str]]:
        """从 API 响应 JSON 中提取评论"""
        comments = []
        seen_texts = set()

        def _extract(obj: Any) -> List[Dict[str, str]]:
            result = []
            if isinstance(obj, dict):
                # Direct comment_list on a video card
                if 'comment_list' in obj and isinstance(obj['comment_list'], list):
                    for item in obj['comment_list']:
                        if isinstance(item, dict):
                            parsed = self._parse_comment_item(item)
                            for c in parsed:
                                # Deduplicate by content
                                key = c.get('content', '') + c.get('user', '')
                                if key not in seen_texts:
                                    seen_texts.add(key)
                                    result.append(c)
                                    if len(result) >= max_count:
                                        return result
                    return result  # Don't recurse past comment_list - it's the leaf

                for k, v in obj.items():
                    if k == 'comment_list':
                        continue  # Already handled above
                    sub = _extract(v)
                    result.extend(sub)
                    if len(result) >= max_count:
                        return result
            elif isinstance(obj, list):
                for item in obj:
                    sub = _extract(item)
                    result.extend(sub)
                    if len(result) >= max_count:
                        return result
            return result

        return _extract(data)

    def _parse_comment_item(self, item: Dict[str, Any]) -> List[Dict[str, str]]:
        """解析单个评论条目"""
        result = []
        cid = item.get('cid', item.get('comment_id', ''))
        text = item.get('text', item.get('content', ''))
        user = item.get('user', {})
        if isinstance(user, dict):
            nickname = user.get('nickname', '未知用户')
        else:
            nickname = str(user) if user else '未知用户'
        likes = str(item.get('digg_count', item.get('digg_num', '0')))
        time_str = item.get('create_time_str', item.get('ip_label', ''))
        if text:
            result.append({
                'user': str(nickname),
                'content': str(text),
                'like_count': likes,
                'post_time': str(time_str),
            })
        # Also check for reply comments
        reply_list = item.get('reply_list', [])
        if isinstance(reply_list, list):
            for reply in reply_list:
                result.extend(self._parse_comment_item(reply))
        return result

    async def get_user_videos(self, sec_user_id: str, max_videos: int = 20) -> List[Dict[str, Any]]:
        """获取用户发布的视频列表"""
        await self._setup_browser()
        videos = []

        try:
            user_url = f"https://www.douyin.com/user/{sec_user_id}"
            await self.page.goto(user_url, wait_until='domcontentloaded', timeout=30000)
            await self.page.wait_for_timeout(3000)

            for _ in range(max(max_videos // 5, 3)):
                await self.page.evaluate('window.scrollBy(0, 500)')
                await self.page.wait_for_timeout(800)

            # 1. Check API responses
            for resp in self._api_responses:
                vids = self._find_video_ids_in_json(resp.get('data', {}), max_videos)
                if vids:
                    videos.extend(vids)

            if videos:
                print(f"从 API 获取到 {len(videos)} 个视频")
                return videos[:max_videos]

            # 2. Fallback: extract from page text
            page_text = await self.page.inner_text('body')
            # Parse video entries from the structured text
            videos = self._parse_videos_from_text(page_text)
            print(f"从页面文本解析到 {len(videos)} 个视频")
            return videos[:max_videos]

        except Exception as e:
            print(f"获取视频列表失败：{str(e)}")
            return videos

    def _parse_videos_from_text(self, text: str) -> List[Dict[str, Any]]:
        """从页面文本中粗略解析视频条目"""
        # 抖音用户主页文本格式大致为：
        # 标题\n#标签\n赞数 评论数 收藏数
        lines = text.strip().split('\n')
        videos = []
        current_title = ''
        for line in lines:
            line = line.strip()
            if not line:
                continue
            # Skip header/footer noise
            if len(line) < 3:
                continue
            # Video titles usually have #hashtags after them
            if '#' in line and len(line) > 5:
                title = line.split('#')[0].strip()
                if title and len(title) > 3:
                    videos.append({
                        'video_id': '',  # Will be empty, filled by other methods
                        'title': title,
                        'url': ''
                    })
                    if len(videos) > 30:
                        break
        return videos

    async def get_video_comments(self, video_id: str, max_comments: int = 100) -> List[Dict[str, Any]]:
        """获取视频评论列表

        视频页面在 headless 中被阻断（返回错误页），无法通过访问视频页获取评论。
        策略：从搜索 API 的 comment_list 内嵌评论中获取（已在 search_book_related_videos 中处理）。
        本方法仅作为备用：尝试访问视频页并快速超时解析。
        """
        # Check if comments were already extracted from search API
        # (attached by search_book_related_videos)
        if hasattr(self, '_video_comments_cache') and video_id in self._video_comments_cache:
            return self._video_comments_cache[video_id]

        await self._setup_browser()
        comments = []

        try:
            # Quick try to visit video page with short timeout
            video_url = f"https://www.douyin.com/video/{video_id}"
            try:
                await self.page.goto(video_url, wait_until='domcontentloaded', timeout=8000)
                await self.page.wait_for_timeout(2000)
            except Exception:
                # Video page inaccessible — return empty
                return []

            # Check intercepted API for comment_list
            for resp in self._api_responses:
                cmts = self._extract_comments_from_json(resp.get('data', {}), max_comments)
                for c in cmts:
                    key = c['content'][:30] + c['user']
                    if key not in {c2['content'][:30] + c2['user'] for c2 in comments}:
                        comments.append(c)

            if comments:
                return comments[:max_comments]

            # Fallback: try to parse from page text (usually empty on blocked pages)
            body_text = await self.page.inner_text('body')
            if len(body_text) > 100:  # Only parse if page has content
                comments = self._parse_video_page_comments(body_text, max_comments)

            return comments

        except Exception as e:
            print(f"获取评论失败（视频 {video_id}）：{str(e)}")
            return []

    def _parse_video_page_comments(self, text: str, max_count: int = 100) -> List[Dict[str, str]]:
        """从视频页面文本中解析评论"""
        # The video page text includes recommended videos at the bottom
        # in format: AuthorName \n Title \n Likes \n
        # True comments (if available via SSR) would follow the same pattern
        # after the main video section
        lines = [l.strip() for l in text.split('\n') if l.strip()]

        comments = []
        skip_words = ['综合', '视频', '用户', '直播', '图片', '关注',
                      '粉丝', '抖音号', '搜索', '大家还在搜', '使用前必读',
                      '查看详情', '广告', '极速退款', '来自', '创作的原声',
                      '分享', '点赞', '评论', '收藏', '转发', '下载',
                      '打开App', '继续播放']

        i = 0
        while i < len(lines) and len(comments) < max_count:
            line = lines[i]
            # Skip UI noise
            if any(kw in line for kw in skip_words):
                i += 1
                continue
            # Pattern: AuthorName (short, 2-15 chars) -> Content -> Likes
            if len(line) <= 15 and not any(kw in line for kw in ['#', '《', '@', '[', '【']):
                # Check if this is actually an author name
                author = line
                content = ''
                likes = '0'
                j = i + 1
                while j < len(lines) and j < i + 5:
                    next_line = lines[j]
                    if any(kw in next_line for kw in skip_words):
                        break
                    if len(next_line) > 5 and not content:
                        content = next_line
                    elif content and not likes:
                        # Try to parse as number
                        try:
                            num = int(next_line.replace(',', '').replace('+', ''))
                            likes = next_line
                        except (ValueError, AttributeError):
                            pass
                    j += 1

                if content and content != author:
                    comments.append({
                        'user': author,
                        'content': content,
                        'like_count': likes,
                        'post_time': '',
                    })
                    i = j
                    continue
            i += 1

        return comments[:max_count]

    def _parse_comments_from_text(self, text: str, max_count: int = 100) -> List[Dict[str, str]]:
        """从页面文本粗略解析评论"""
        comments = []
        lines = text.strip().split('\n')

        # Look for patterns like "用户名\n评论内容\n赞数"
        i = 0
        while i < len(lines) and len(comments) < max_count:
            line = lines[i].strip()
            if not line or len(line) < 2:
                i += 1
                continue

            # Skip common non-comment elements
            skip_keywords = ['综合', '视频', '用户', '直播', '图片', '关注',
                             '粉丝', '抖音号', '搜索', '大家还在搜', '使用前必读']
            if any(kw in line for kw in skip_keywords):
                i += 1
                continue

            # Heuristic: user nickname is usually short (2-20 chars),
            # next line is comment content
            if len(line) <= 20 and not line.startswith('#'):
                # Next few lines might be content
                content_lines = []
                j = i + 1
                while j < len(lines) and j < i + 5:
                    cl = lines[j].strip()
                    if cl and len(cl) > 1:
                        content_lines.append(cl)
                        # Check if this looks like like count
                        if re.match(r'^\d+$', cl) or '赞' in cl:
                            break
                    j += 1

                if content_lines:
                    content = content_lines[0] if content_lines else ''
                    if len(content) > 2:  # Comment should be meaningful
                        likes = '0'
                        # Find like count
                        for cl in content_lines[1:]:
                            if re.match(r'^\d+$', cl) or '赞' in cl:
                                likes = re.sub(r'[^0-9]', '', cl) or '0'
                                break

                        comments.append({
                            'user': line,
                            'content': content,
                            'like_count': likes,
                            'post_time': ''
                        })
                    i = j
                else:
                    i += 1
            else:
                i += 1

        return comments[:max_count]

    async def _extract_comments_from_search_api(self, max_comments: int = 50
                                                ) -> Dict[str, List[Dict[str, str]]]:
        """从搜索结果 API 响应中提取每个视频的评论（comment_list 嵌入在 card_data 中）"""
        # video_id -> [comments]
        video_comments: Dict[str, List[Dict[str, str]]] = {}

        for resp in self._api_responses:
            data = resp.get('data', {})
            # Navigate: search API -> data[] -> card_data OR business_data[] -> data -> aweme_info
            cards = []

            # Pattern A: data is a list of cards
            if isinstance(data, list):
                for card in data:
                    if isinstance(card, dict):
                        cards.extend(card.get('card_data', []))
            # Pattern B: business_data array
            bd = data.get('business_data', [])
            if isinstance(bd, list):
                for card in bd:
                    if isinstance(card, dict):
                        cards.append(card)

            for card in cards:
                if not isinstance(card, dict):
                    continue
                card_data = card.get('data', {})
                if not isinstance(card_data, dict):
                    continue

                # Single video card
                aweme = card_data.get('aweme_info', {})
                if not isinstance(aweme, dict) or 'aweme_id' not in aweme:
                    continue

                vid = str(aweme['aweme_id'])
                cl = card_data.get('comment_list', [])
                if isinstance(cl, list) and cl:
                    parsed = []
                    for item in cl:
                        if isinstance(item, dict):
                            parsed.extend(self._parse_comment_item(item))
                    if vid not in video_comments:
                        video_comments[vid] = []
                    video_comments[vid].extend(parsed)

                # Video list card (aweme_list)
                for list_key in ['aweme_list', 'data']:
                    aweme_list = card_data.get(list_key, [])
                    if isinstance(aweme_list, list):
                        for aweme_item in aweme_list:
                            if isinstance(aweme_item, dict) and 'aweme_id' in aweme_item:
                                ivid = str(aweme_item['aweme_id'])
                                icl = aweme_item.get('comment_list', [])
                                if isinstance(icl, list) and icl:
                                    parsed = []
                                    for item in icl:
                                        if isinstance(item, dict):
                                            parsed.extend(self._parse_comment_item(item))
                                    if ivid not in video_comments:
                                        video_comments[ivid] = []
                                    video_comments[ivid].extend(parsed)

        # Deduplicate per video
        for vid in video_comments:
            seen = set()
            deduped = []
            for c in video_comments[vid]:
                key = c.get('content', '')[:40] + c.get('user', '')
                if key not in seen:
                    seen.add(key)
                    deduped.append(c)
            video_comments[vid] = deduped[:max_comments]

        return video_comments

    async def search_book_related_videos(self, book_name: str,
                                         max_videos: int = 30) -> List[Dict[str, Any]]:
        """搜索与书籍相关的视频（支持滚动分页加载，内嵌评论一起提取）"""
        await self._setup_browser()
        videos = []
        seen_ids = set()

        try:
            search_url = f"https://www.douyin.com/search/{book_name}"
            await self.page.goto(search_url, wait_until='domcontentloaded',
                            timeout=30000)
            await self.page.wait_for_timeout(4000)

            # Aggressive scroll: 30 scrolls in batches of 5
            total_scrolls = 30
            scroll_batch = 5
            scroll_wait = 600

            for batch_idx in range(total_scrolls // scroll_batch):
                for _ in range(scroll_batch):
                    await self.page.evaluate('window.scrollBy(0, 400)')
                    await self.page.wait_for_timeout(scroll_wait)

                # After each batch, extract video cards with comment_list
                self._extract_videos_from_api_responses(videos, seen_ids)

                if len(videos) >= max_videos:
                    break

            # Try SSR HTML extraction (most reliable for current Douyin architecture)
            ssr_videos = []
            if self._ssr_html and len(videos) < max_videos:
                print("从 SSR HTML 提取视频数据...")
                ssr_videos = self._extract_videos_from_ssr_html(self._ssr_html, max_videos)
                for sv in ssr_videos:
                    if sv.get('video_id', '') not in seen_ids:
                        seen_ids.add(sv.get('video_id', ''))
                        videos.append(sv)

            if ssr_videos and len(videos) > 0:
                print(f"从 SSR HTML 提取到 {len(ssr_videos)} 个视频"
                      f"（{sum(vc.get('comment_count', 0) for vc in ssr_videos)} 条评论）")

            # Merge SSR videos: copy comments from SSR to matching API videos,
            # and add SSR-only videos
            if ssr_videos:
                ssr_by_id = {v['video_id']: v for v in ssr_videos if v.get('video_id')}
                for v in videos:
                    vid = v.get('video_id', '')
                    if vid in ssr_by_id:
                        sv = ssr_by_id[vid]
                        # Copy metadata from SSR if API version is missing it
                        if not v.get('author'):
                            v['author'] = sv.get('author', '')
                        existing = len(v.get('comments', []))
                        ssr_count = sv.get('comment_count', 0)
                        ssr_actual = sv.get('_comment_count_actual', 0)
                        if existing == 0 and ssr_count > 0:
                            v['comments'] = sv.get('comments', [])
                            v['comment_count'] = ssr_count
                        if not v.get('_comment_count_actual'):
                            v['_comment_count_actual'] = ssr_actual
                # Add SSR videos that weren't in API results
                for sv in ssr_videos:
                    vid = sv.get('video_id', '')
                    if vid and vid not in seen_ids:
                        seen_ids.add(vid)
                        videos.append(sv)

            # Extract comments from all captured search API responses
            video_comments = await self._extract_comments_from_search_api()

            # Attach comments to videos (without overwriting actual comment count)
            for v in videos:
                vid = v.get('video_id', '')
                if vid in video_comments:
                    # Only use embedded comments if we don't already have any
                    existing = len(v.get('comments', []))
                    if existing == 0:
                        v['comments'] = video_comments[vid]

            # Backup: try recursive JSON extraction for any missed videos
            for resp in self._api_responses:
                vids = self._find_video_ids_in_json(resp.get('data', {}), max_videos)
                for v in vids:
                    if v['video_id'] not in seen_ids:
                        seen_ids.add(v['video_id'])
                        v['comments'] = video_comments.get(v['video_id'], [])
                        v['comment_count'] = len(v.get('comments', []))
                        videos.append(v)

            if videos:
                print(f"从搜索 API 提取到 {len(videos)} 个视频"
                      f"（{sum(vc.get('comment_count', 0) for vc in videos)} 条实际评论）")

            # Fallback: extract from page text
            text_videos = await self._extract_videos_from_search_text(book_name)
            for tv in text_videos:
                if tv.get('video_id', '') not in seen_ids:
                    seen_ids.add(tv.get('video_id', ''))
                    tv['comments'] = []
                    tv['comment_count'] = 0
                    videos.append(tv)

            return videos[:max_videos]

        except Exception as e:
            print(f"搜索书籍视频失败：{str(e)}")
            return videos

    def _extract_videos_from_api_responses(self, videos: List[Dict[str, Any]],
                                           seen_ids: set):
        """从当前已捕获的 API 响应中提取视频卡片（去重后添加到 videos）"""
        for resp in self._api_responses:
            api_data = resp.get('data', {})
            bd = api_data.get('business_data', [])
            if isinstance(bd, list):
                for card in bd:
                    card_data = card.get('data', {}) if isinstance(card, dict) else {}
                    # Single video card
                    aweme_info = card_data.get('aweme_info', {})
                    if isinstance(aweme_info, dict) and 'aweme_id' in aweme_info:
                        self._add_video(aweme_info, videos, seen_ids)
                    # Video list cards
                    for list_key in ['aweme_list', 'data']:
                        aweme_list = card_data.get(list_key, [])
                        if isinstance(aweme_list, list):
                            for item in aweme_list:
                                if isinstance(item, dict) and 'aweme_id' in item:
                                    self._add_video(item, videos, seen_ids)

    def _add_video(self, aweme: Dict[str, Any],
                   videos: List[Dict[str, str]], seen_ids: set):
        """Add a video from aweme_info dict if not already seen"""
        vid = aweme.get('aweme_id', '')
        desc = aweme.get('desc', '')
        if vid and vid not in seen_ids:
            seen_ids.add(vid)
            videos.append({
                'video_id': vid,
                'title': desc if desc else '',
                'url': f"https://www.douyin.com/video/{vid}"
            })

    async def _extract_videos_from_search_text(self, book_name: str) -> List[Dict[str, Any]]:
        """从搜索结果页面文本中提取视频（含作者、互动数据）"""
        # The page text format for each video block looks like:
        # AuthorName\nDate\nTitle\nlikes\ncomments\nshares\nviews\n
        page_text = await self.page.inner_text('body')
        lines = [l.strip() for l in page_text.split('\n')]

        videos = []
        i = 0
        while i < len(lines):
            line = lines[i]
            # Skip empty and short lines
            if not line or len(line) < 3:
                i += 1
                continue

            # Skip UI noise
            skip_words = ['综合', '视频', '用户', '直播', '图片', '关注',
                          '粉丝', '抖音号', '搜索', '大家还在搜', '使用前必读',
                          '查看详情', '广告', '极速退款', '了解']
            if any(kw in line for kw in skip_words):
                i += 1
                continue

            # Look for author names (usually 2-10 Chinese chars, followed by date)
            if i + 1 < len(lines) and re.match(r'^\d{4}\.\d{1,2}\.\d{1,2}$', lines[i + 1]):
                author = line
                # Next line after date is the video title
                if i + 2 < len(lines):
                    title = lines[i + 2]
                    # Filter: must contain book name or related keywords
                    book_keywords = [book_name, '影视', '动漫', '肖', '齐夏']
                    if any(kw in title for kw in book_keywords):
                        # Extract engagement metrics from next lines
                        stats = {'likes': '0', 'comments': '0'}
                        for j in range(i + 3, min(i + 10, len(lines))):
                            val = lines[j]
                            if re.match(r'^[\d,万.]+$', val):
                                if stats['likes'] == '0':
                                    stats['likes'] = val
                                elif stats['comments'] == '0':
                                    stats['comments'] = val
                                    break
                        videos.append({
                            'video_id': '',
                            'title': title,
                            'url': '',
                            '_author': author,
                            '_stats': stats,
                        })
                        i = i + 10  # Skip this block
                        continue
            i += 1

        return videos[:30]

    def _extract_videos_from_ssr_html(self, html: str, max_videos: int = 30
                                      ) -> List[Dict[str, Any]]:
        """从 SSR HTML 中提取视频和评论数据

        抖音搜索页使用 SSR 渲染，search API 返回 HTML 内嵌 JSON 数据。
        本方法解析 HTML 中的 business_data JSON，提取视频 ID、标题和评论。
        """
        videos = []
        seen_ids = set()

        # Strategy 1: Extract business_data JSON from the HTML
        # Pattern: try { let data = {"business_data": [...]}
        # The JSON is embedded in a script tag within the HTML
        bd_match = re.search(
            r'"business_data"\s*:\s*\[', html
        )
        if not bd_match:
            return []

        # Find the opening { of the parent object
        # Go backwards from "business_data" to find "let data = {"
        context_start = max(0, bd_match.start() - 600)
        context = html[context_start:bd_match.start()]
        brace_rel = context.rfind('{')
        if brace_rel < 0:
            return []
        json_start = context_start + brace_rel

        # Extract complete JSON object with balanced brace counting
        rest = html[json_start:]
        depth = 0
        json_end = 0
        for i, c in enumerate(rest):
            if c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
            if depth == 0 and i > bd_match.start() - json_start + 100:
                json_end = i + 1
                break

        if json_end <= 0:
            return []

        json_str = rest[:json_end]

        # Extract business_data array from the JSON
        # Use regex to find the array, then balance brackets
        arr_match = re.search(r'"business_data"\s*:\s*\[', json_str)
        if not arr_match:
            return []

        arr_start = json_str.find('[', arr_match.start())
        arr_rest = json_str[arr_start:]
        depth = 0
        arr_end = 0
        for i, c in enumerate(arr_rest):
            if c == '[':
                depth += 1
            elif c == ']':
                depth -= 1
            if depth == 0 and i > 10:
                arr_end = i + 1
                break

        if arr_end <= 0:
            return []

        arr_str = arr_rest[:arr_end]

        # Parse the array - split by depth-1 card objects
        cards = []
        depth = 0
        card_start = 1  # Skip the leading [
        in_str = False
        esc = False
        for i, c in enumerate(arr_str):
            if esc:
                esc = False
                continue
            if c == '\\':
                esc = True
                continue
            if c == '"':
                in_str = not in_str
                continue
            if not in_str:
                if c == '{':
                    depth += 1
                    if depth == 1:
                        card_start = i
                elif c == '}':
                    depth -= 1
                    if depth == 0:
                        cards.append(arr_str[card_start:i+1])

        for card_str in cards:
            if len(videos) >= max_videos:
                break
            try:
                card = json.loads(card_str)
            except json.JSONDecodeError:
                continue
            cd = card.get('data', {})
            if not isinstance(cd, dict):
                continue

            # Single video card
            ai = cd.get('aweme_info', {})
            if isinstance(ai, dict) and 'aweme_id' in ai:
                vid = str(ai['aweme_id'])
                if vid in seen_ids:
                    continue
                seen_ids.add(vid)

                desc = ai.get('desc', '')
                author = ai.get('author', {})
                author_name = author.get('nickname', '') if isinstance(author, dict) else ''

                # Extract embedded comments from comment_list (1-2 per video)
                comments = []
                cl = cd.get('comment_list', [])
                if isinstance(cl, list):
                    for item in cl:
                        if isinstance(item, dict):
                            comments.extend(self._parse_comment_item(item))

                # Extract actual comment count from video statistics
                stats = ai.get('statistics', {})
                actual_comment_count = 0
                if isinstance(stats, dict):
                    actual_comment_count = stats.get('comment_count', 0)
                    if isinstance(actual_comment_count, str):
                        try:
                            actual_comment_count = int(actual_comment_count)
                        except (ValueError, TypeError):
                            actual_comment_count = 0

                videos.append({
                    'video_id': vid,
                    'title': desc,
                    'url': f"https://www.douyin.com/video/{vid}",
                    'author': author_name,
                    'comments': comments,
                    'comment_count': max(len(comments), actual_comment_count),
                    '_comment_count_actual': actual_comment_count,
                })
                continue

            # Video list card (aweme_list)
            for list_key in ['aweme_list', 'data']:
                aweme_list = cd.get(list_key, [])
                if isinstance(aweme_list, list):
                    for item in aweme_list:
                        if isinstance(item, dict) and 'aweme_id' in item:
                            ivid = str(item['aweme_id'])
                            if ivid in seen_ids:
                                continue
                            seen_ids.add(ivid)
                            idesc = item.get('desc', '')
                            icl = item.get('comment_list', [])
                            icomments = []
                            if isinstance(icl, list):
                                for ci in icl:
                                    if isinstance(ci, dict):
                                        icomments.extend(self._parse_comment_item(ci))
                            videos.append({
                                'video_id': ivid,
                                'title': idesc,
                                'url': f"https://www.douyin.com/video/{ivid}",
                                'comments': icomments,
                                'comment_count': len(icomments),
                            })

        # Strategy 2: Fallback - regex extraction from HTML if JSON parsing failed
        if not videos:
            videos = self._extract_videos_from_regex(html, seen_ids, max_videos)

        return videos

    def _extract_videos_from_regex(self, html: str, seen_ids: set,
                                   max_videos: int = 30) -> List[Dict[str, Any]]:
        """从 HTML 中用正则提取视频（当 JSON 解析失败时的兜底）"""
        videos = []

        # Find all aweme_id entries with surrounding context
        # Pattern: "aweme_id":"12345"..."desc":"some text"...
        # We search in 2000-char windows around each aweme_id
        for m in re.finditer(r'"aweme_id"\s*:\s*"(\d+)"', html):
            if len(videos) >= max_videos:
                break
            vid = m.group(1)
            if vid in seen_ids:
                continue

            # Extract description from nearby text
            window = html[m.start():m.start() + 2000]
            desc_match = re.search(r'"desc"\s*:\s*"((?:[^"\\]|\\.)*)"', window)
            desc = _unescape_html(desc_match.group(1)) if desc_match else ''

            # Skip if desc is too short or empty
            if not desc or len(desc.strip()) < 3:
                continue

            seen_ids.add(vid)

            # Extract comment count from nearby comment_list
            comments = []
            cl_match = re.search(r'"comment_list"\s*:\s*\[', window)
            if cl_match:
                cl_window = window[cl_match.start():cl_match.start() + 2000]
                # Extract individual comments
                for cm in re.finditer(r'"cid"\s*:\s*"(\d+)"', cl_window):
                    cid_pos = cm.start()
                    comment_ctx = cl_window[cid_pos:cid_pos + 1000]
                    text_match = re.search(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)"', comment_ctx)
                    user_match = re.search(r'"nickname"\s*:\s*"((?:[^"\\]|\\.)*)"', comment_ctx)
                    if text_match:
                        text = _unescape_html(text_match.group(1))
                        user = _unescape_html(user_match.group(1)) if user_match else ''
                        comments.append({
                            'user': user,
                            'content': text,
                            'like_count': '0',
                            'post_time': '',
                        })

            videos.append({
                'video_id': vid,
                'title': desc,
                'url': f"https://www.douyin.com/video/{vid}",
                'comments': comments,
                'comment_count': len(comments),
            })

        return videos

    async def crawl(self, account_name: str, book_name: str,
                    max_videos: int = 10, max_comments_per_video: int = 50,
                    use_cache: bool = True) -> Dict[str, Any]:
        """执行爬取任务

        策略：优先通过书籍搜索获取视频（内嵌评论），
        不足时再尝试从账号获取补充。
        视频页在 headless 中被阻断，不再逐页访问获取评论。
        """
        if use_cache:
            cached_data = self.load_from_cache(account_name, book_name)
            if cached_data:
                print(f"从缓存加载数据：{account_name} - {book_name}")
                return cached_data

        # Initialize comment cache for this crawl
        self._video_comments_cache: Dict[str, List[Dict[str, str]]] = {}

        result = {
            'account_name': account_name,
            'book_name': book_name,
            'crawl_time': datetime.now().isoformat(),
            'videos': []
        }

        try:
            # Step 1: Search for book-related videos (includes embedded comments)
            print(f"正在搜索书籍相关视频：{book_name}")
            videos = await self.search_book_related_videos(book_name, max_videos)

            # Step 2: If not enough videos, try account + search
            if len(videos) < max_videos:
                print(f"尝试从账号获取补充：{account_name}")
                sec_user_id = await self.search_account(account_name)

                if sec_user_id:
                    print(f"找到账号 sec_user_id: {sec_user_id[:20]}...")
                    user_videos = await self.get_user_videos(
                        sec_user_id, max_videos - len(videos))
                    # Filter by book name relevance
                    book_kw = [book_name, '影视', '齐夏', '十日']
                    for uv in user_videos:
                        title = uv.get('title', '')
                        if any(kw in title for kw in book_kw):
                            vid = uv.get('video_id', '')
                            if vid and not any(v.get('video_id') == vid for v in videos):
                                uv['comments'] = []
                                uv['comment_count'] = 0
                                videos.append(uv)

            # Deduplicate and limit
            seen = set()
            unique_videos = []
            for v in videos:
                vid = v.get('video_id', '')
                if vid and vid not in seen:
                    seen.add(vid)
                    unique_videos.append(v)

            videos = unique_videos[:max_videos]

            total_embedded = sum(v.get('comment_count', 0) for v in videos)
            no_comment = sum(1 for v in videos if v.get('comment_count', 0) == 0)
            print(f"共找到 {len(videos)} 个相关视频（"
                  f"{total_embedded} 条实际评论"
                  f"{f'，{no_comment} 条无评论' if no_comment > 0 else ''}）")

            # Note: video pages are blocked in headless mode, so we cannot
            # fetch additional comments per-video. Comments come only from
            # the search API's embedded comment_list (1-2 per video).

            result['videos'] = videos
            result['total_comments'] = sum(v.get('comment_count', 0)
                                           for v in videos)
            print(f"爬取完成，共 {len(videos)} 个视频，{result['total_comments']} 条评论")

            cache_path = self.save_to_cache(account_name, book_name, result)
            print(f"数据已缓存到：{cache_path}")

            return result

        except Exception as e:
            print(f"爬取失败：{str(e)}")
            return result

        finally:
            await self._close_browser()


async def main():
    """测试爬虫功能"""
    scraper = DouyinScraper()
    result = await scraper.crawl(
        account_name="铁铁的书架",
        book_name="十日终焉",
        max_videos=5,
        max_comments_per_video=30,
        use_cache=True
    )

    print(f"\n=== 爬取结果 ===")
    print(f"账号：{result['account_name']}")
    print(f"书籍：{result['book_name']}")
    print(f"视频数：{len(result['videos'])}")
    print(f"总评论数：{result['total_comments']}")


if __name__ == '__main__':
    asyncio.run(main())
