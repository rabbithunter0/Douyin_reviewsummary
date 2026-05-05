import argparse
import os

from analysis import main_analysis_workflow
from report_generator import generate_report


def main():
    parser = argparse.ArgumentParser(description='抖音评论分析报告生成工具')

    # 数据源选择
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument('--live', action='store_true',
                              help='实时爬取抖音数据')
    source_group.add_argument('--input', dest='input_file', default='data/sample.json',
                              help='输入数据文件路径（默认使用 sample.json）')

    # 实时爬取参数
    parser.add_argument('--account', default='铁铁的书架',
                        help='抖音账号名称（实时模式）')
    parser.add_argument('--book', default='十日终焉',
                        help='书籍名称（实时模式）')
    parser.add_argument('--max-videos', type=int, default=10,
                        help='最多爬取的视频数（实时模式）')
    parser.add_argument('--max-comments', type=int, default=50,
                        help='每个视频最多爬取的评论数（实时模式）')
    parser.add_argument('--no-cache', action='store_true',
                        help='不使用缓存，强制重新爬取（实时模式）')

    # 输出配置
    parser.add_argument('--output', default='reports/十日终焉读者反馈分析报告.pdf',
                        help='PDF 输出路径')
    args = parser.parse_args()

    # 确保输出目录存在
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)

    try:
        # 执行完整的分析流程
        if args.live:
            print("=== 实时爬取模式 ===")
            analysis_results = main_analysis_workflow(
                use_live=True,
                account=args.account,
                book=args.book,
                max_videos=args.max_videos,
                max_comments_per_video=args.max_comments,
                use_cache=not args.no_cache
            )
        else:
            print("=== 文件模式 ===")
            analysis_results = main_analysis_workflow(data_file=args.input_file)

        # 生成 PDF 报告，传递分析结果
        output_path = generate_report(analysis_results, args.output)

        print(f"\n✅ 报告生成成功：{output_path}")
        print(f"📊 文件大小：{os.path.getsize(output_path) / 1024:.2f} KB")

    except Exception as e:
        print(f"❌ 报告生成失败：{str(e)}")
        raise


if __name__ == '__main__':
    main()
