"""Populate the local course list with report-free Hello Algo courses."""

import os
from datetime import timedelta

from apps.courses.content_services import change_chapter_status, create_chapter
from apps.courses.models import Course, CourseSchedule
from apps.courses.services import (
    ActorContext,
    apply_for_course,
    create_course,
    publish_course,
    review_enrollment,
)
from apps.experiments.design import normalized_design
from apps.experiments.models import TaskPublication
from apps.experiments.services import publish_publication
from django.db import transaction
from django.utils import timezone

SOURCE_CODE = "HELLO-ALGO-JAVA"
TRACE = "hello-algo-course-catalog"
WEEKLY_SLOTS = {
    "HA-COMPLEXITY": (1, 1, 2, "算法实验室 A201"),
    "HA-LINEAR-HASH": (2, 3, 4, "算法实验室 A202"),
    "HA-TREES-HEAPS": (3, 5, 6, "算法实验室 A201"),
    "HA-GRAPH": (4, 1, 2, "算法实验室 A202"),
    "HA-SEARCH-SORT": (4, 5, 6, "算法实验室 A201"),
    "HA-ALGO-DESIGN": (5, 3, 4, "算法实验室 A202"),
}
COURSES = (
    (
        "HA-COMPLEXITY", "算法复杂度与性能分析",
        "用操作计数和输入规模比较算法，理解时间与空间之间的取舍。",
        (
            ("输入规模与基本操作", "以元素比较为基本操作，手算 4 个元素的顺序查找次数。"),
            ("常见复杂度增长阶",
             "把常数、对数、线性和平方增长放在同一张表里，比较规模翻倍的影响。"),
            ("递归与额外空间", "画出递归求和的调用栈，再用迭代实现对照额外空间。"),
        ),
        "复杂度估算练习",
        (
            ("两个独立循环各执行 n 次，合计是什么时间复杂度？",
             ("O(log n)", "O(n)", "O(n²)"), (1,), "两段线性操作相加后仍为线性阶。"),
            ("哪些量会计入算法的额外空间？",
             ("调用栈", "已给定的输入数组", "运行时申请的辅助数组"), (0, 2),
             "额外空间计入调用栈和辅助存储，输入本身不计入。"),
        ),
        (1, 2, 3, 4),
    ),
    (
        "HA-LINEAR-HASH", "线性数据结构与哈希", "比较线性容器和哈希表的接口、查找成本与边界条件。",
        (
            ("数组和链表", "以中间插入为例，分别统计数组的元素搬移和链表的定位与指针更新。"),
            ("栈与队列", "手推括号匹配和任务排队，体会最近进入与最早进入的两种访问次序。"),
            ("哈希冲突与负载因子", "在容量为 8 的哈希表中插入 4 个键，对比链地址与线性探测。"),
        ),
        "容器选型测验",
        (
            ("要优先撤销最近一次操作，应该使用什么结构？",
             ("队列", "集合", "栈"), (2,), "撤销顺序遵循后进先出。"),
            ("哪些机制可以处理哈希冲突？",
             ("链地址法", "线性探测", "遇到冲突就丢弃新键"), (0, 1),
             "链地址法保存同桶键，线性探测在其他槽位寻找空位。"),
        ),
        (1, 2, 3, 4, 5, 6),
    ),
    (
        "HA-TREES-HEAPS", "树、堆与优先队列", "从二叉树遍历到堆顶操作，理解层次结构和优先级调度。",
        (
            ("二叉树与遍历次序", "使用同一棵 7 节点树手推前序、中序与层序，解释三种顺序的区别。"),
            ("二叉搜索树", "比较顺序和乱序插入的树高，用两个子节点的删除场景理解中序后继。"),
            ("堆与 Top-k", "从成绩流中保留最大的 3 个分数，记录每次更新堆顶的输入。"),
        ),
        "树和优先队列测验",
        (
            ("对键互异的二叉搜索树做哪种遍历可得到升序序列？",
             ("中序遍历", "后序遍历", "层序遍历"), (0,), "中序访问遵循左子树、根、右子树。"),
            ("使用固定大小的堆维护最大的 k 个元素，应使用哪种堆？",
             ("大顶堆", "小顶堆", "无需维护堆序"), (1,),
             "小顶堆堆顶是当前候选中最容易被淘汰的值。"),
        ),
        (1, 4, 5),
    ),
    (
        "HA-GRAPH", "图论基础与图遍历", "用邻接表表达网络，掌握广度优先和深度优先遍历。",
        (
            ("图的表示", "把同一张 5 节点无向图写成邻接矩阵和邻接表，比较两种存储的空间开销。"),
            ("广度优先遍历", "按入队次序手推遍历层次，求从起点到各节点的最少边数。"),
            ("深度优先遍历与连通分量", "在含孤立节点的图中枚举未访问的起点，统计连通分量。"),
        ),
        "图的表示与遍历测验",
        (
            ("在无权图中求两节点之间的最少边数，优先使用哪种方法？",
             ("按编号从小到大扫描", "广度优先遍历", "只做一次深度优先遍历"), (1,),
             "广度优先遍历按距离分层，首次到达即取得最少边数。"),
            ("在含环无向图中，哪些做法能避免重复扩展已发现的节点？",
             ("用访问集合记录节点", "只在所有边扫描完后记录访问", "将节点加入队列时立即标记"),
             (0, 2), "标记已发现节点可防止环和多条路径造成重复入队。"),
        ),
        (1, 2, 5, 6),
    ),
    (
        "HA-SEARCH-SORT", "搜索与排序算法",
        "训练二分边界和排序算法选型，关注重复值、稳定性和输入形态。",
        (
            ("二分查找和插入边界",
             "在有序数组 [1, 4, 4, 9] 中分别找出两个 4 的下标，并核对缺失目标。"),
            ("基础排序与选择", "对比近乎有序和逆序数组，记录插入排序在两种输入下的搬移次数。"),
            ("归并排序与稳定性", "用带原始下标的重复键，跟踪归并时相等键的相对位置。"),
        ),
        "查找边界与排序测验",
        (
            ("在 [1, 4, 4, 9] 中把 4 插在相同元素之前，下标是多少？",
             ("0", "1", "3"), (1,), "左插入边界是第一个大于等于 4 的位置。"),
            ("稳定排序保证了哪种性质？",
             ("相等键保留原相对顺序", "只使用常数额外空间", "任意输入都只扫描一次"), (0,),
             "稳定性只约束相等键的相对顺序。"),
        ),
        (1, 2, 3, 5, 6),
    ),
    (
        "HA-ALGO-DESIGN", "算法设计：分治、回溯与动态规划",
        "按问题结构选择分治、搜索树或状态转移方法。",
        (
            ("分治与子问题合并", "画出归并排序的递归树，标出分解、递归求解和合并三个步骤。"),
            ("回溯、剪枝与去重",
             "为含重复元素的子集问题画搜索树，区分同层去重与下一层的合法选择。"),
            ("动态规划与背包", "比较 0-1 背包的一维正序和倒序更新，用单件物品说明差异。"),
        ),
        "搜索树和状态转移测验",
        (
            ("回溯试过当前选择并返回后，下一步应该做什么？",
             ("丢弃所有未搜索的分支", "清空整个结果集", "撤销当前选择，再试同层其余分支"), (2,),
             "回溯恢复当前层的状态，以便其他分支共享同一前缀。"),
            ("哪些做法符合 0-1 背包的每件物品最多选一次约束？",
             ("二维表使用上一行的状态", "一维表从小容量到大容量更新", "一维表从大容量到小容量更新"),
             (0, 2), "这两种做法都让当前更新只读到处理当前物品之前的状态。"),
        ),
        (1, 3, 4, 6),
    ),
)


def make_question(spec):
    title, options, correct, explanation = spec
    return {
        "title": title,
        "task_type": "SINGLE_CHOICE" if len(correct) == 1 else "MULTIPLE_CHOICE",
        "description": "",
        "options": [{"id": str(index), "text": text} for index, text in enumerate(options)],
        "correct_option_ids": [str(index) for index in correct],
        "explanation": explanation,
    }


@transaction.atomic
def seed_course(spec, source, roster, context, now):
    code, title, summary, chapters, experiment_title, questions, student_numbers = spec
    Course.objects.select_for_update().get(pk=source.pk)
    existing = Course.objects.filter(code=code).first()
    if existing:
        if existing.owner_id != source.owner_id or existing.title != title:
            raise RuntimeError(f"Course code already in use: {code}")
        return existing

    teacher = source.owner
    course = create_course(
        actor=teacher, code=code, title=title, summary=summary,
        description=f"{summary} 主题参考《Hello 算法》Java 版。通过小规模例子手算、验证和复盘。",
        visibility="PUBLIC", enrollment_mode="APPROVAL", capacity=30,
        enrollment_start=now - timedelta(days=1), enrollment_end=now + timedelta(days=21),
        teaching_start=now - timedelta(days=1), teaching_end=now + timedelta(days=56),
        term=source.term, context=context,
    )
    published_chapters = []
    for position, (name, activity) in enumerate(chapters, 1):
        chapter = create_chapter(
            course_id=course.public_id, actor=teacher, position=position,
            title=name, summary=activity, content=f"## 课堂练习\n\n{activity}", context=context,
        )
        published_chapters.append(change_chapter_status(
            chapter_id=chapter.public_id, actor=teacher, expected_version=chapter.row_version,
            status="PUBLISHED", context=context,
        ))
    course = publish_course(
        course_id=course.public_id, actor=teacher, expected_version=course.row_version,
        context=context,
    )
    for number in student_numbers:
        student = roster[f"demo-student-{number:03}"]
        enrollment = apply_for_course(
            course_id=course.public_id, student=student, application_message="本地课程演示",
            context=ActorContext(student.public_id, "USER", TRACE),
        )
        review_enrollment(
            course_id=course.public_id, enrollment_id=enrollment.public_id, decision="APPROVE",
            note="本地课程演示", actor=teacher, expected_version=enrollment.row_version,
            context=context,
        )

    guidance = "完成本课程的选择题练习，每题分值相同。"
    design = normalized_design({
        "guidance": guidance,
        "report_requirements": "",
        "questions": [make_question(question) for question in questions],
        "part_maxima": {"CHOICE": "100.00", "PROGRAMMING": "0.00", "REPORT": "0.00"},
    }, None)
    publication = TaskPublication.objects.create(
        course=course, course_chapter=published_chapters[-1], title=experiment_title,
        description=guidance, experiment_spec=design, report_required=False,
        audience_mode="ALL_ACTIVE", review_mode="MANUAL", window_start=now - timedelta(hours=1),
        window_end=now + timedelta(days=14),
    )
    _publication, status = publish_publication(
        course_id=course.public_id, publication_id=publication.public_id,
        actor=teacher, expected_version=publication.row_version, selected_ids=[], context=context,
    )
    if status != 201:
        raise RuntimeError(f"Unexpected publication status: {status}")
    return course


def main():
    if os.environ.get("APP_ENV") != "local":
        raise RuntimeError("This seed is for the local demonstration database.")
    source = Course.objects.select_related("owner", "term").get(
        code=SOURCE_CODE, status="PUBLISHED",
    )
    roster = {
        enrollment.student.username: enrollment.student
        for enrollment in source.enrollments.filter(status="ACTIVE").select_related("student")
    }
    context = ActorContext(source.owner.public_id, "TEACHING", TRACE)
    now = timezone.now()
    for spec in COURSES:
        course = seed_course(spec, source, roster, context, now)
        if course.status == Course.Status.PUBLISHED and not course.weekly_schedules.exists():
            weekday, start, end, classroom = WEEKLY_SLOTS[course.code]
            CourseSchedule.objects.get_or_create(
                course=course, weekday=weekday, start_period=start, end_period=end,
                week_start=0, week_end=0, week_parity="ALL", defaults={"classroom": classroom},
            )
        print(course.code, course.public_id, course.title, course.status)


if __name__ == "__main__":
    main()
