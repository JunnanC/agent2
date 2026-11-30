"""Add review fixtures to the existing local Hello Algo Java course.

Run through Django's shell in the local backend container.
"""

import os
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from textwrap import dedent
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from apps.courses.models import Course
from apps.courses.services import ActorContext
from apps.experiments.assessment import read_draft, save_draft, submit_choices
from apps.experiments.assessment_parts import questions_for
from apps.experiments.design import normalized_design
from apps.experiments.environments import validate_environment
from apps.experiments.models import (
    AssessmentRun,
    AssessmentSection,
    TaskPublication,
    TeachingEnvironment,
)
from apps.experiments.services import publish_publication
from apps.experiments.workspace_assessment import enter_workspace, request_attempt
from apps.labtemplates.models import TemplateVersion
from apps.reports.assessment_reports import attach_template, grade_report, submit_report
from apps.reports.models import ReportSubmission
from apps.reports.word_review import WORD
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.utils import timezone

COURSE_CODE = "HELLO-ALGO-JAVA"
TRACE = "hello-algo-java-project-review"
ENVIRONMENT_NAME = "【演示】Hello 算法 Java 评审环境"
BINARY_TITLE = "【演示】实验六：二分查找重复值边界"
KNAPSACK_TITLE = "【演示】实验七：0-1 背包与贪心反例"
BACKTRACK_TITLE = "【演示】实验八：回溯去重与子集计数"

BINARY_SOURCE = dedent("""\
    import java.io.BufferedInputStream;
    import java.util.Scanner;

    public class Main {
        public static void main(String[] args) {
            Scanner in = new Scanner(new BufferedInputStream(System.in));
            int n = in.nextInt(), target = in.nextInt();
            int[] values = new int[n];
            for (int i = 0; i < n; i++) values[i] = in.nextInt();
            System.out.println(bounds(values, target));
        }

        static String bounds(int[] values, int target) {
            // TODO: 返回目标第一次和最后一次出现的下标。
            return "-1 -1";
        }
    }
    """)
BINARY_ANSWER = BINARY_SOURCE.replace(
    '        // TODO: 返回目标第一次和最后一次出现的下标。\n        return "-1 -1";',
    """        int first = boundary(values, target, false);
        if (first == values.length || values[first] != target) return "-1 -1";
        return first + " " + (boundary(values, target, true) - 1);
    }

    static int boundary(int[] values, int target, boolean afterEqual) {
        int left = 0, right = values.length;
        while (left < right) {
            int mid = left + (right - left) / 2;
            if (values[mid] < target || (afterEqual && values[mid] == target)) {
                left = mid + 1;
            } else {
                right = mid;
            }
        }
        return left;""",
)

KNAPSACK_SOURCE = dedent("""\
    import java.io.BufferedInputStream;
    import java.util.Scanner;

    public class Main {
        public static void main(String[] args) {
            Scanner in = new Scanner(new BufferedInputStream(System.in));
            int n = in.nextInt(), capacity = in.nextInt();
            int[] weights = new int[n], values = new int[n];
            for (int i = 0; i < n; i++) {
                weights[i] = in.nextInt();
                values[i] = in.nextInt();
            }
            System.out.println(bestValue(weights, values, capacity));
        }

        static int bestValue(int[] weights, int[] values, int capacity) {
            // TODO: 每个物品至多选一次，求不超容量的最大总价值。
            return 0;
        }
    }
    """)
KNAPSACK_ANSWER = KNAPSACK_SOURCE.replace(
    "        // TODO: 每个物品至多选一次，求不超容量的最大总价值。\n        return 0;",
    """        int[] dp = new int[capacity + 1];
        for (int i = 0; i < weights.length; i++) {
            for (int c = capacity; c >= weights[i]; c--) {
                dp[c] = Math.max(dp[c], dp[c - weights[i]] + values[i]);
            }
        }
        return dp[capacity];""",
)

BACKTRACK_SOURCE = dedent("""\
    import java.io.BufferedInputStream;
    import java.util.Arrays;
    import java.util.Scanner;

    public class Main {
        public static void main(String[] args) {
            Scanner in = new Scanner(new BufferedInputStream(System.in));
            int n = in.nextInt(), target = in.nextInt();
            int[] values = new int[n];
            for (int i = 0; i < n; i++) values[i] = in.nextInt();
            Arrays.sort(values);
            System.out.println(count(values, 0, target));
        }

        static int count(int[] values, int start, int remaining) {
            // TODO: 每个位置最多使用一次，相同数值组合只计一次。
            return 0;
        }
    }
    """)


def programming(title, description, starter, samples, hidden, explanation):
    def cases(values):
        return [{"input": stdin + "\n", "output": stdout + "\n"} for stdin, stdout in values]

    return {
        "title": title,
        "task_type": "PROGRAMMING",
        "description": description,
        "starter_code": starter,
        "samples": cases(samples),
        "hidden_cases": cases(hidden),
        "explanation": explanation,
        "timeout_seconds": 5,
    }


def choice(title, options, answers, explanation):
    return {
        "title": title,
        "task_type": "SINGLE_CHOICE" if len(answers) == 1 else "MULTIPLE_CHOICE",
        "description": "",
        "options": [{"id": key, "text": value} for key, value in zip("abcd", options, strict=True)],
        "correct_option_ids": list(answers),
        "explanation": explanation,
    }


BINARY = programming(
    "输出目标的左右边界",
    "第一行输入 n 和目标值 x，随后输入 n 个非降序的 32 位有符号整数。"
    "输出 x 第一次和最后一次出现的下标（从 0 开始，中间空一格），不存在则输出 -1 -1。"
    "0 ≤ n ≤ 200000。设计算法，使最坏查找时间为 O(log n)，不计读取输入。",
    BINARY_SOURCE,
    [("6 4\n1 4 4 4 8 9", "1 3"), ("5 3\n-2 0 1 5 9", "-1 -1")],
    [
        ("0 7", "-1 -1"),
        ("1 -6\n-6", "0 0"),
        ("5 2\n2 2 2 2 2", "0 4"),
        ("6 -4\n-4 -4 -1 0 5 8", "0 1"),
        ("5 10\n-3 0 1 10 10", "3 4"),
        ("5 2147483647\n-2147483648 0 1 2147483647 2147483647", "3 4"),
    ],
    "分别定位第一个大于等于目标和第一个严格大于目标的位置，避免用目标加一造成整数溢出。",
)
KNAPSACK = programming(
    "限重装包，求最大价值",
    "第一行输入物品数 n 和容量 C，随后 n 行每行输入重量 w 和价值 v。"
    "每个物品至多选择一次，相同重量和价值的两件物品仍可分别选择。"
    "输出重量总和不超过 C 的最大价值。0 ≤ n ≤ 200，0 ≤ C ≤ 1000，"
    "1 ≤ w ≤ 1000，0 ≤ v ≤ 1000000。",
    KNAPSACK_SOURCE,
    [("3 5\n2 3\n3 4\n4 6", "7"), ("3 50\n10 60\n20 100\n30 120", "220")],
    [
        ("0 8", "0"),
        ("2 0\n1 7\n2 4", "0"),
        ("2 3\n4 20\n5 90", "0"),
        ("1 6\n3 9", "9"),
        ("4 6\n3 12\n3 12\n5 18\n6 23", "24"),
        ("5 11\n2 9\n3 10\n4 11\n5 18\n6 20", "39"),
    ],
    "一维动态规划需要倒序枚举容量，才能确保当前物品只使用一次。",
)
BACKTRACK = programming(
    "去重后有多少种子集",
    "第一行输入 n 和目标和 T，随后输入 n 个正整数，顺序任意。"
    "输出元素和等于 T 的不同组合数量。每个输入位置最多使用一次，"
    "组合按元素的多重集合去重，T 为 0 时空组合算一种。允许 n 为 0。"
    "0 ≤ n ≤ 20，0 ≤ T ≤ 1000，1 ≤ 输入值 ≤ 1000。",
    BACKTRACK_SOURCE,
    [("5 5\n3 1 2 2 4", "3"), ("3 6\n2 2 2", "1")],
    [
        ("0 0", "1"),
        ("0 3", "0"),
        ("4 0\n1 2 2 3", "1"),
        ("5 8\n1 1 1 1 1", "0"),
        ("6 5\n5 2 1 2 1 3", "4"),
        ("7 10\n4 4 6 6 1 1 8", "3"),
    ],
    "排序后仅跳过同一搜索层的重复值。递归进入下一层时仍可使用另一件同值元素。",
)

KNAPSACK_CHOICES = [
    choice(
        "压缩为一维数组后，容量应按哪个方向更新？",
        ("从大到小", "从小到大", "无固定方向", "仅更新满容量"), "a",
        "倒序更新可以保留上一次迭代的小容量状态。",
    ),
    choice(
        "哪些样例可以区分常见的错误解法？",
        ("单件物品但容量够装两份", "单位价值优先会错过更优组合",
         "只有一件物品且恰好装下", "容量为零且所有物品超重"), "ab",
        "前两个样例分别检验重复使用物品和错误套用分数背包贪心策略。",
    ),
]
BACKTRACK_CHOICES = [
    choice(
        "排序后有两个相邻且相等的元素，什么时候跳过后一项？",
        ("后一项位于当前搜索层的第一个分支", "两项都能作为当前层的候选起点",
         "任何时候都跳过后一项", "仅当目标和为零时"), "b",
        "去除同一层的重复分支，保留跨层选取多个相等元素的合法组合。",
    ),
]
REPORT_REQUIREMENTS = (
    "用 Word 写出输入、期望输出和实际输出。至少复现一次按单位价值选取失败的反例，"
    "并解释容量倒序更新如何避免重复选取同一件物品。"
)


def word_file(name, paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>" for text in paragraphs)
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", """\
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Override PartName="/word/document.xml"
 ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>""")
        archive.writestr("_rels/.rels", """\
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Target="word/document.xml"
 Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>
</Relationships>""")
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{WORD}"><w:body>{body}</w:body></w:document>',
        )
    return SimpleUploadedFile(
        name, output.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def environment_for(course):
    environment = course.lab_environments.filter(language="java").order_by("id").first()
    if environment is None:
        reference = TemplateVersion.objects.select_related("resource_profile").get(
            template__course=course, template__name="实验三：Java 在线编程", status="PUBLISHED",
        )
        environment = TeachingEnvironment(
            course=course, name=ENVIRONMENT_NAME, language="java",
            runtime_adapter=reference.runtime_adapter, image=reference.image,
            cpu_millicores=reference.resource_profile.cpu_millicores,
            memory_mb=reference.resource_profile.memory_mb,
        )
        validate_environment(environment)
        environment.save()
    validate_environment(environment)
    return environment


def publication_for(course, context, environment, spec, now):
    title, position, question, choices, scores, start, end = spec
    has_report = scores[2] > 0
    guidance = f"参考《Hello 算法》Java 版第 {position} 章。请完成题目，记录边界样例的验证结果。"
    with transaction.atomic():
        Course.objects.select_for_update().get(pk=course.pk)
        item = TaskPublication.objects.filter(course=course, title=title).first()
        if item is None:
            design = normalized_design({
                "guidance": guidance,
                "report_requirements": REPORT_REQUIREMENTS if has_report else "",
                "questions": [*choices, question],
                "part_maxima": dict(zip(("CHOICE", "PROGRAMMING", "REPORT"), scores, strict=True)),
            }, environment)
            item = TaskPublication.objects.create(
                course=course, course_chapter=course.chapters.get(position=position),
                title=title, description=guidance, environment=environment,
                experiment_spec=design, report_required=has_report, audience_mode="ALL_ACTIVE",
                review_mode="MANUAL", window_start=now + timedelta(days=start),
                window_end=now + timedelta(days=end),
            )
    if not item.direct_assessment:
        raise RuntimeError(f"Unexpected existing publication: {item.public_id}")
    if item.status != "DRAFT":
        return item
    if has_report and not item.report_template_asset_id:
        item = attach_template(publication=item, expected_version=item.row_version, file=word_file(
            "0-1背包实验报告模板.docx",
            (title, "一、目标与输入", "二、期望输出和实际输出", "三、贪心反例", "四、复杂度和改进"),
        ))
    item, status = publish_publication(
        course_id=course.public_id, publication_id=item.public_id, actor=course.owner,
        expected_version=item.row_version, selected_ids=[], context=context,
    )
    if status != 201:
        raise RuntimeError(f"Unexpected publication result: {status}")
    return item


def save_answer(task, question, data, *, language=""):
    params = {"actor": task.student, "task_id": task.public_id, "question_id": question.public_id,
              "language": language}
    draft = read_draft(**params)
    if any(draft[key] != value for key, value in data.items()):
        draft = save_draft(**params, expected_version=draft["row_version"], data=data)
    return draft["row_version"]


def submit_program(task, source):
    if AssessmentRun.objects.filter(task=task, mode=AssessmentRun.Mode.FINAL).exclude(
        status="COMPLETED", result_status="PLATFORM_ERROR",
    ).exists():
        return
    question = questions_for(task).get(task_type="PROGRAMMING")
    version = save_answer(task, question, {"files": {"Main.java": source}}, language="java")
    request_attempt(
        actor=task.student, task_id=task.public_id, question_id=question.public_id,
        language="java", expected_version=version, stdin="", mode=AssessmentRun.Mode.FINAL,
    )


REPORTS = (
    (
        "容量 50，物品（重量，价值）依次为 (10,60)、(20,100)、(30,120)。",
        "按单位价值挑出前两件，总价值 160，剩余容量 20。动态规划选择后两件，总重量 50，输出 220。",
        "补充样例：单件重量 3、价值 9，容量 6 时输出 9。"
        "一维数组从大到小更新，避免本轮重复取同一件。",
    ),
    (
        "容量 6，四件物品为 (3,12)、(3,12)、(5,18)、(6,23)。",
        "选择两件重量为 3 的独立物品，期望与本地记录均为 24。两件参数相同仍是两个可选物品。",
        "我验证了空背包输出 0。还需写出一个按单位价值选取会失效的用例。",
    ),
    (
        "容量 3，两件物品为 (4,20)、(5,90)。期望与本地记录均为 0。",
        "另外对比容量 50 的三件物品样例，贪心与最优值分别为 160 和 220。",
        "用一行数组记录每个容量的最优值，空间复杂度为 O(C)。",
    ),
)


def seed_knapsack(task, index, teacher):
    enter_workspace(actor=task.student, task_id=task.public_id)
    if not AssessmentSection.objects.filter(task=task, kind="CHOICE", status="SUBMITTED").exists():
        versions = {}
        for question in questions_for(task).exclude(task_type="PROGRAMMING"):
            selected = question.marking_spec["correct_option_ids"]
            if index == 1 and question.task_type == "MULTIPLE_CHOICE":
                selected = selected[:1]
            versions[question.public_id] = save_answer(
                task, question, {"selected_option_ids": selected},
            )
        submit_choices(
            actor=task.student, task_id=task.public_id, versions=versions, trace_id=TRACE,
        )
    if index == 0:
        submit_program(task, KNAPSACK_ANSWER)
    report = ReportSubmission.objects.filter(task=task).first()
    if report is None:
        submit_report(actor=task.student, task_id=task.public_id, file=word_file(
            f"0-1背包-演示报告-{index + 1:02}.docx",
            ("0-1 背包演示报告", "目标：核对动态规划和按单位价值贪心的边界。", *REPORTS[index]),
        ))
        report = ReportSubmission.objects.get(task=task)
    if index == 0 and report.status == "SUBMITTED":
        feedback = "能复现贪心失效和重复取物的边界。建议补充容量为零的用例和时间复杂度分析。"
        grade_report(
            task=task, actor=teacher, score=Decimal("36.00"), feedback=feedback,
            expected_version=report.row_version, comments=[{"paragraph": 4, "text": feedback}],
        )


def main():
    if os.environ.get("APP_ENV") != "local":
        raise RuntimeError("This seed is for the local demonstration database.")
    course = Course.objects.select_related("owner").get(code=COURSE_CODE, status="PUBLISHED")
    context = ActorContext(course.owner.public_id, "TEACHING", TRACE)
    now = timezone.now()
    with transaction.atomic():
        Course.objects.select_for_update().get(pk=course.pk)
        environment = environment_for(course)
    specifications = (
        (BINARY_TITLE, 10, BINARY, [], (0, 100, 0), -1, 14),
        (KNAPSACK_TITLE, 14, KNAPSACK, KNAPSACK_CHOICES, (20, 40, 40), -1, 18),
        (BACKTRACK_TITLE, 13, BACKTRACK, BACKTRACK_CHOICES, (20, 80, 0), 3, 21),
    )
    binary, knapsack, future = [
        publication_for(course, context, environment, spec, now) for spec in specifications
    ]
    binary_sources = {
        "demo-student-001": BINARY_ANSWER,
        "demo-student-002": BINARY_SOURCE,
        "demo-student-003": BINARY_ANSWER.replace("System.out.println(", "System.out.printLine("),
    }
    if binary.status == "PUBLISHED" and binary.window_start <= now < binary.window_end:
        for name, source in binary_sources.items():
            task = binary.tasks.select_related("student").get(student__username=name)
            enter_workspace(actor=task.student, task_id=task.public_id)
            submit_program(task, source)
    if knapsack.status == "PUBLISHED" and knapsack.window_start <= now < knapsack.window_end:
        for index, name in enumerate(binary_sources):
            task = knapsack.tasks.select_related("student").get(student__username=name)
            seed_knapsack(task, index, course.owner)
    for item in (binary, knapsack, future):
        print(item.public_id, item.title, item.status, f"tasks={item.tasks.count()}")


if __name__ == "__main__":
    main()
