import { useId, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { assessmentPartsApi, labAssessmentApi, teachingApi, type LabCase, type LabDesignInput, type LabEnvironment, type LabEnvironmentInput, type LabQuestion } from "@edu/api-client";
import { allPages } from "@/lib/all-pages";
import { useToast } from "@edu/ui";
import { apiErrorMessage } from "@/lib/format";
import { LabEnvironments } from "./lab-environments";
import "./lab-workbench.css";

const fieldLabels = { CHOICE: "选择题", PROGRAMMING: "编程题", REPORT: "报告" } as const;
const kindLabels = { SINGLE_CHOICE: "单选题", MULTIPLE_CHOICE: "多选题", PROGRAMMING: "编程题" } as const;
const codeEntry = { python: "main.py", c: "main.c", cpp: "main.cpp", java: "Main.java", go: "main.go" } as const;

const normalizeNumber = (value: string) => value.replace(/^0+(?=\d)/, "");

function localDate(value: string) {
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function blankDesign(): LabDesignInput {
  return {
    course_chapter_id: "", title: "", guidance: "", report_requirements: "", environment_id: "",
    window_start: localDate(new Date().toISOString()), window_end: "",
    questions: [], part_maxima: { CHOICE: "0", PROGRAMMING: "0", REPORT: "0" },
  };
}

function newQuestion(task_type: LabQuestion["task_type"]): LabQuestion {
  return task_type === "PROGRAMMING"
    ? { task_type, title: "", description: "", explanation: "", starter_code: "", timeout_seconds: 5,
        samples: [{ input: "", output: "" }], hidden_cases: [{ input: "", output: "" }] }
    : { task_type, title: "", description: "", explanation: "",
        options: [{ id: "A", text: "" }, { id: "B", text: "" }], correct_option_ids: [] };
}

export function LabDesignDialog({ courseId, publicationId, onClose, onSaved }: {
  courseId: string;
  publicationId: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const formId = useId();
  const [busy, setBusy] = useState(false);
  const saved = useQuery({
    queryKey: ["experiment-design", courseId, publicationId],
    queryFn: () => labAssessmentApi.design(courseId, publicationId), enabled: Boolean(publicationId),
  });
  const environments = useQuery({
    queryKey: ["lab-environments", courseId],
    queryFn: () => labAssessmentApi.environments(courseId),
  });
  let initial: LabDesignInput | undefined;
  if (saved.data) {
    const { design, title, window_start, window_end, environment_id } = saved.data;
    initial = {
      ...design, title, course_chapter_id: saved.data.course_chapter_id ?? "", environment_id: environment_id ?? "",
      window_start: localDate(window_start), window_end: localDate(window_end),
      questions: design.questions.map((item) => {
        const language = item.question_spec.allowed_languages?.[0];
        const code = language ? item.question_spec.starter_files?.[language]?.[codeEntry[language]] : "";
        return {
          task_type: item.task_type, title: item.title, description: item.description,
          explanation: item.marking_spec.explanation ?? "", options: item.question_spec.options,
          correct_option_ids: item.marking_spec.correct_option_ids, samples: item.question_spec.samples,
          hidden_cases: item.marking_spec.hidden_cases, starter_code: code,
          timeout_seconds: language ? item.question_spec.limits?.[language]?.timeout_seconds : undefined,
        };
      }),
    };
  }
  const failed = (saved.isError && !saved.data) || (environments.isError && !environments.data);
  const formReady = Boolean((initial || !publicationId) && environments.data && !failed);
  return <main className="lab-design-page"><header className="lab-design-header"><h1>{publicationId ? "编辑实验草稿" : "新建实验"}</h1><div className="page-actions">
      <button className="btn" type="button" disabled={busy} onClick={onClose}>取消</button>
      <button className="btn primary" type="submit" form={formId}
        disabled={!formReady || busy}>保存实验草稿</button>
    </div></header>
    {environments.isError && environments.data && <p role="alert">实验环境列表刷新失败，已保留当前草稿和选择。 <button type="button" className="btn" onClick={() => void environments.refetch()}>重试</button></p>}
    {failed
      ? <p role="alert">读取失败。 <button className="btn" onClick={() => {
          if (publicationId) void saved.refetch();
          void environments.refetch();
        }}>重试</button></p>
      : publicationId && !initial || environments.isPending ? <p role="status">正在加载实验配置…</p>
      : <LabDesignForm key={publicationId} courseId={courseId}
          initial={initial ?? blankDesign()} environments={environments.data?.rows ?? []}
          originalTimes={saved.data ? { window_start: saved.data.window_start, window_end: saved.data.window_end } : undefined}
          reportTemplateName={saved.data?.report_template?.file_name}
          target={saved.data ? { id: publicationId, version: saved.data.row_version } : undefined}
          formId={formId} onBusyChange={setBusy} onSaved={onSaved} />}
  </main>;
}

function LabDesignForm({ courseId, initial, environments, target, formId, onBusyChange, onSaved, reportTemplateName, originalTimes }: {
  courseId: string;
  initial: LabDesignInput;
  originalTimes?: { window_start: string; window_end: string };
  environments: LabEnvironment[];
  target?: { id: string; version: number };
  reportTemplateName?: string;
  formId: string;
  onBusyChange: (busy: boolean) => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const environmentId = useId();
  const [creatingEnvironment, setCreatingEnvironment] = useState(false);
  const [createdEnvironment, setCreatedEnvironment] = useState<(LabEnvironmentInput & { public_id: string })>();
  const chapters = useQuery({
    queryKey: ["lab-design-chapters", courseId],
    queryFn: () => allPages(page => teachingApi.courseResource<{ public_id: string; title: string }>(courseId, "chapters", { page })),
  });
  const [savedTemplateName, setSavedTemplateName] = useState(reportTemplateName);
  const [form, setForm] = useState(initial);
  const latestForm = useRef(form);
  latestForm.current = form;
  const [purpose, setPurpose] = useState("");
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [removeTemplate, setRemoveTemplate] = useState(false);
  const [reportFile, setReportFile] = useState<File | null>(null);
  const [choiceCount, setChoiceCount] = useState("5");
  const [programCount, setProgramCount] = useState("0");
  const [conversation, setConversation] = useState<string[]>([]);
  const [savedTarget, setSavedTarget] = useState(target);
  const [active, setActive] = useState(0);
  const question = form.questions[active];
  const environment = environments.find((item) => item.public_id === form.environment_id)
    ?? (createdEnvironment?.public_id === form.environment_id ? createdEnvironment : undefined);
  function update<K extends keyof LabDesignInput>(key: K, value: LabDesignInput[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }
  const changeQuestion = (changed: LabQuestion) =>
    setForm((current) => ({ ...current, questions: current.questions.map((item, index) => index === active ? changed : item) }));
  function addQuestion(kind: LabQuestion["task_type"]) {
    update("questions", [...form.questions, newQuestion(kind)]);
    setActive(form.questions.length);
  }

  const suggest = useMutation({
    mutationFn: async (submission: { purpose: string; snapshot: LabDesignInput }) => ({
      draft: await labAssessmentApi.suggest(courseId, submission.purpose, environment?.language, { choice_count: Number(choiceCount), programming_count: Number(programCount), history: conversation.slice(-10), existing_titles: submission.snapshot.questions.map(item => item.title), existing_questions: submission.snapshot.questions, file: sourceFile ?? undefined }),
      submission,
    }),
    onMutate: () => onBusyChange(true),
    onSettled: () => onBusyChange(false),
    onSuccess: ({ draft, submission }) => {
      if (latestForm.current !== submission.snapshot) {
        toast.notify("生成期间表单已修改，已保留你的编辑，请根据当前内容重新生成", "error");
        return;
      }
      if ((draft.application_mode === "update" && (
        draft.questions.length !== 1 || draft.target_index == null
        || !Number.isInteger(draft.target_index) || draft.target_index < 0
        || draft.target_index >= submission.snapshot.questions.length
      )) || (draft.application_mode !== "append" && draft.questions.length > 50)) {
        toast.notify("生成结果不符合题目更新范围，当前内容已保留，请重试", "error");
        return;
      }
      const replace = draft.application_mode === "replace";
      const update = draft.application_mode === "update" && draft.target_index != null;
      if (!replace && !update && submission.snapshot.questions.length + draft.questions.length > 50) {
        toast.notify("追加后超过50题，已保留当前内容，请减少生成数量", "error");
        return;
      }
      setConversation(current => [...current, submission.purpose, `已生成 ${draft.questions.length} 题：${draft.questions.map(item => item.title).join("、")}`]);
      setActive(replace ? 0 : update ? draft.target_index! : submission.snapshot.questions.length);
      setForm((current) => ({
        ...current,
        guidance: replace ? draft.guidance : update ? current.guidance : current.guidance || draft.guidance,
        questions: replace ? draft.questions : update
          ? current.questions.map((item, index) => index === draft.target_index ? draft.questions[0]! : item)
          : [...current.questions, ...draft.questions],
      }));
      toast.notify(replace ? "题目已完整替换，请核对题意和答案" : update
        ? "指定题目已更新，请核对题干、选项、答案和解析"
        : "题目草稿已加入，请核对题意和答案，可继续提出修改要求");
    },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });
  const save = useMutation({
    mutationFn: async () => {
      const result = await labAssessmentApi.saveDesign(courseId, {
        ...form,
        remove_report_template: removeTemplate && !reportFile,
        window_start: originalTimes && form.window_start === localDate(originalTimes.window_start)
          ? originalTimes.window_start : new Date(form.window_start).toISOString(),
        window_end: originalTimes && form.window_end === localDate(originalTimes.window_end)
          ? originalTimes.window_end : new Date(form.window_end).toISOString(),
      }, savedTarget);
      setSavedTarget({ id: result.public_id, version: result.row_version });
      if (removeTemplate) setSavedTemplateName(undefined);
      setRemoveTemplate(false);
      if (reportFile && Number(form.part_maxima.REPORT) > 0) {
        const uploaded = await assessmentPartsApi.uploadTemplate(courseId, result.public_id, reportFile, result.row_version);
        setSavedTarget({ id: result.public_id, version: uploaded.row_version });
        setSavedTemplateName(reportFile.name);
        setReportFile(null);
      }
      return result;
    },
    onSuccess: () => { toast.notify("实验草稿已保存"); onSaved(); },
    onMutate: () => onBusyChange(true),
    onSettled: () => onBusyChange(false),
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (reportFile && Number(form.part_maxima.REPORT) <= 0) { toast.notify("已选择报告模板，请先设置报告满分", "error"); return; }
    if (Number(form.part_maxima.REPORT) > 0 && !reportFile && !savedTemplateName && !removeTemplate) { toast.notify("请上传教师报告模板", "error"); return; }
    if (!save.isPending && !suggest.isPending) save.mutate();
  }

  return <><form className="lab-form" id={formId} onSubmit={submit}>
    <div className="lab-fields">
      <label>实验名称<input className="field" value={form.title} required maxLength={180}
        onChange={(event) => update("title", event.target.value)} /></label>
      <div className="lab-environment-field"><label htmlFor={environmentId}>实验环境</label>
      <div className="lab-environment-controls"><select id={environmentId} className="field" value={form.environment_id}
        onChange={(event) => update("environment_id", event.target.value)}>
        <option value="">{environments.length || createdEnvironment ? "请选择环境（编程题必选）" : "暂无实验环境，请先创建"}</option>
        {environments.map((item) => <option key={item.public_id} value={item.public_id}>{item.display_name}</option>)}
        {createdEnvironment && !environments.some(item => item.public_id === createdEnvironment.public_id) &&
          <option value={createdEnvironment.public_id}>{createdEnvironment.name}</option>}
      </select><button className="btn" type="button" disabled={save.isPending || suggest.isPending}
        onClick={() => setCreatingEnvironment(true)}>创建实验环境</button></div></div>
      <label className="lab-chapter-field">所属课程章节<select className="field" value={form.course_chapter_id ?? ""}
        disabled={chapters.isPending || chapters.isError}
        onChange={event => update("course_chapter_id", event.target.value)}>
        <option value="">未分配章节</option>
        {chapters.data?.map(item => <option key={item.public_id} value={item.public_id}>{item.title}</option>)}
      </select>{chapters.isError && <span role="alert">章节读取失败。<button type="button" className="btn sm" onClick={() => void chapters.refetch()}>重试</button></span>}</label>
      <label>开放时间<input className="field" type="datetime-local" value={form.window_start} required
        onChange={(event) => update("window_start", event.target.value)} /></label>
      <label>截止时间<input className="field" type="datetime-local" value={form.window_end} required
        onChange={(event) => update("window_end", event.target.value)} /></label>
    </div>
    <div className="lab-fields lab-maxima">
      {Object.entries(fieldLabels).map(([key, label]) => {
        const kind = key as keyof LabDesignInput["part_maxima"];
        return <label key={kind}>{label}满分<input className="field" type="number" step="0.01" required
          min="0" max="999.99" value={form.part_maxima[kind]}
          onChange={(event) => { event.currentTarget.value = normalizeNumber(event.currentTarget.value); update("part_maxima", { ...form.part_maxima, [kind]: event.currentTarget.value }); }} /></label>;
      })}
    </div>
    <label>实验指导<textarea className="field" rows={4} maxLength={30000} value={form.guidance}
      onChange={(event) => update("guidance", event.target.value)} /></label>
    <FileSelection label="上传报告模板（Word）" accept=".docx" file={reportFile}
      savedName={removeTemplate ? undefined : savedTemplateName}
      onChange={file => { setReportFile(file); if (file && Number(form.part_maxima.REPORT) === 0) update("part_maxima", { ...form.part_maxima, REPORT: "100" }); }}
      onRemoveSaved={() => setRemoveTemplate(true)} />
    <p className="subtle">学生下载教师附件，在本地填写后上传报告。</p>
    {removeTemplate && <p role="status">保存草稿后删除原报告模板。<button type="button" className="btn sm" onClick={() => setRemoveTemplate(false)}>撤销删除</button></p>}
    <section className="lab-section">
      <h3>题目</h3>
      <FileSelection label="识别题目文件" accept=".docx,.txt" file={sourceFile} onChange={setSourceFile} />
      <p className="subtle">题目文件用于本次 AI 识别；生成的题目随草稿保存。</p>
      <div className="lab-fields">
        <label>选择题数量（0 表示不生成）<input className="field" type="number" min={0} max={50} value={choiceCount} onChange={event => { event.currentTarget.value = normalizeNumber(event.currentTarget.value); setChoiceCount(event.currentTarget.value); }} /></label>
        <label>编程题数量（0 表示不生成）<input className="field" type="number" min={0} max={50} value={programCount} onChange={event => { event.currentTarget.value = normalizeNumber(event.currentTarget.value); setProgramCount(event.currentTarget.value); }} /></label>
      </div>
      {conversation.length > 0 && <details><summary>出题对话记录</summary>{conversation.map((message, index) => <p key={index}>{index % 2 ? "AI：" : "教师："}{message}</p>)}</details>}
      <div className="lab-inline-action">
        <label>与 AI 对话<textarea rows={3} className="field" value={purpose} maxLength={4000}
          onChange={(event) => setPurpose(event.target.value)} placeholder="输入出题要求，或继续要求补充、调整题目" /></label>
        <button className="btn" type="button"
          disabled={(!purpose.trim() && !sourceFile) || Number(choiceCount) + Number(programCount) === 0 || (Number(programCount) > 0 && !environment) || suggest.isPending || save.isPending}
          onClick={() => suggest.mutate({ purpose: purpose.trim(), snapshot: form })}>{suggest.isPending ? "正在生成…" : "生成 AI 草稿"}</button>
      </div>
      <div className="page-actions">
        {Object.entries(kindLabels).map(([kind, label]) => (
          <button className="btn sm" type="button" key={kind} disabled={form.questions.length >= 50 || suggest.isPending || save.isPending}
            onClick={() => addQuestion(kind as LabQuestion["task_type"])}>添加{label}</button>
        ))}
      </div>
      {form.questions.length > 0 && <div className="lab-question-workspace">
        <nav aria-label="题目列表" className="lab-question-tabs">
          {form.questions.map((item, index) => <button type="button" className="btn" key={index}
            onClick={() => setActive(index)} aria-pressed={active === index}>
            {index + 1}. {item.title || kindLabels[item.task_type]}
          </button>)}
        </nav>
        {question && <div className="lab-form">
          <div className="lab-heading-row">
            <h4>{kindLabels[question.task_type]}</h4>
            <button className="btn sm" type="button" onClick={() => {
              update("questions", form.questions.filter((_, index) => index !== active));
              setActive(Math.max(0, active - 1));
            }}>删除本题</button>
          </div>
          <label>题目名称<input className="field" value={question.title} maxLength={160}
            onChange={(event) => changeQuestion({ ...question, title: event.target.value })} /></label>
          <label>题干<textarea className="field" rows={3} value={question.description} maxLength={20000}
            onChange={(event) => changeQuestion({ ...question, description: event.target.value })} /></label>
          {question.task_type === "PROGRAMMING"
            ? <>
                <label>初始代码 {environment && `· ${codeEntry[environment.language]}`}
                  <textarea className="field lab-code" rows={4} value={question.starter_code ?? ""}
                    onChange={(event) => changeQuestion({ ...question, starter_code: event.target.value })} /></label>
                <label>每例超时（秒）<input className="field" type="number" min="1" max="30"
                  value={question.timeout_seconds ?? 5}
                  onChange={(event) => changeQuestion({ ...question, timeout_seconds: Number(event.target.value) })} /></label>
                <Cases title="公开样例" rows={question.samples ?? []} maximum={20}
                  onChange={(samples) => changeQuestion({ ...question, samples })} />
                <Cases title="隐藏用例" rows={question.hidden_cases ?? []} maximum={100}
                  onChange={(hidden_cases) => changeQuestion({ ...question, hidden_cases })} />
              </>
            : <Choices value={question} onChange={changeQuestion} />}
          <label>题目解析（成绩发布后可见）<textarea className="field" rows={3} value={question.explanation}
            maxLength={20000}
            onChange={(event) => changeQuestion({ ...question, explanation: event.target.value })} /></label>
        </div>}
      </div>}
    </section>
    {save.isPending && <p role="status">正在保存实验草稿…</p>}
  </form>
    {creatingEnvironment && <LabEnvironments courseId={courseId} createOnly
      onCreated={(created) => { setCreatedEnvironment(created); update("environment_id", created.public_id); }}
      onClose={() => setCreatingEnvironment(false)} />}
  </>;
}

function Choices({ value, onChange }: { value: LabQuestion; onChange: (value: LabQuestion) => void }) {
  const options = value.options ?? [];
  const correct = value.correct_option_ids ?? [];
  const multi = value.task_type === "MULTIPLE_CHOICE";
  return <fieldset className="lab-cases">
    <legend>选项与正确答案</legend>
    {options.map((option, index) => <div className="lab-option" key={option.id}>
      <label><input type={multi ? "checkbox" : "radio"} name="lab-correct-option"
        checked={correct.includes(option.id)}
        onChange={() => onChange({ ...value, correct_option_ids: multi
          ? correct.includes(option.id) ? correct.filter((id) => id !== option.id) : [...correct, option.id]
          : [option.id] })} /> 正确</label>
      <input className="field" aria-label={`选项 ${index + 1}`} value={option.text} maxLength={20000}
        onChange={(event) => onChange({ ...value, options: options.map((item) => item.id === option.id
          ? { ...item, text: event.target.value } : item) })} />
      <button className="btn sm" type="button" disabled={options.length <= 2}
        onClick={() => onChange({ ...value, options: options.filter((item) => item.id !== option.id),
          correct_option_ids: correct.filter((id) => id !== option.id) })}>删除</button>
    </div>)}
    <button className="btn sm" type="button" disabled={options.length >= 6} onClick={() => {
      const id = ["A", "B", "C", "D", "E", "F"].find((candidate) => !options.some((item) => item.id === candidate))!;
      onChange({ ...value, options: [...options, { id, text: "" }] });
    }}>添加选项</button>
  </fieldset>;
}

function Cases({ title, rows, maximum, onChange }: {
  title: string; rows: LabCase[]; maximum: number; onChange: (value: LabCase[]) => void;
}) {
  return <fieldset className="lab-cases">
    <legend>{title}</legend>
    {rows.map((item, index) => <div className="lab-case-row" key={index}>
      <label>输入 {index + 1}<textarea className="field lab-code" rows={2} value={item.input}
        onChange={(event) => onChange(rows.map((row, position) => position === index ? { ...row, input: event.target.value } : row))} /></label>
      <label>预期输出<textarea className="field lab-code" rows={2} value={item.output}
        onChange={(event) => onChange(rows.map((row, position) => position === index ? { ...row, output: event.target.value } : row))} /></label>
      <button className="btn sm" type="button" disabled={rows.length <= 1}
        onClick={() => onChange(rows.filter((_, position) => position !== index))}>删除</button>
    </div>)}
    <button className="btn sm" type="button" disabled={rows.length >= maximum}
      onClick={() => onChange([...rows, { input: "", output: "" }])}>新增{title}</button>
  </fieldset>;
}

function FileSelection({ label, accept, file, savedName, onChange, onRemoveSaved }: {
  label: string; accept: string; file: File | null; savedName?: string;
  onChange: (file: File | null) => void; onRemoveSaved?: () => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  return <div className="lab-file-selection">
    <label htmlFor={id}>{label}</label>
    <input id={id} ref={input} className="lab-file-input" type="file" accept={accept} onChange={event => {
      const selected = event.currentTarget.files?.[0];
      if (selected) onChange(selected);
      event.currentTarget.value = "";
    }} />
    <div className="lab-file-controls">
      <button className="btn sm" type="button" onClick={() => input.current?.click()}>{file || savedName ? "替换文件" : "选择文件"}</button>
      {!file && !savedName && <span className="subtle">尚未上传文件</span>}
    </div>
    {(file || savedName) && <div className="lab-file-row">
      <span className="lab-file-name">{file ? "待保存：" : "已保存："}{file?.name ?? savedName}</span>
      <button type="button" className="btn sm" onClick={() => file ? onChange(null) : onRemoveSaved?.()}>
        {file ? "取消选择文件" : "删除报告模板"}
      </button>
    </div>}
  </div>;
}
