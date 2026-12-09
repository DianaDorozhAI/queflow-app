import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { aiCopy, aiError } from "../lib/aiCopy";
import { attachments, contextDocuments, projectRules, taskGitHub, type ContextAttachment, type ContextDocument, type ProjectRule } from "../lib/api";
import { useLang } from "../lib/i18n";
import { qk } from "../lib/queryKeys";
import { Button } from "./ui/Button";
import { ProjectRuleStateButton, RuleTaskLinksDisclosure } from "./RuleTaskLinks";

const labels = {
  ru: {
    title: "Источники", search: "Поиск по источникам", all: "Все", document: "Документы",
    github: "GitHub", attachment: "Вложения", filters: "Тип источника",
    empty: "Загрузите документ, чтобы добавить его в источники проекта.",
    noMatches: "Источники по этому запросу не найдены.",
    loading: "Загружаем источники…", error: "Часть источников не удалось загрузить.", retry: "Повторить",
    openOriginal: "Открыть оригинал", openSourceTask: "Открыть задачу-источник",
    fileContents: "Содержимое документа", excerpt: "Показан фрагмент файла.",
    openError: "Не удалось открыть документ.", download: "Скачать", noPreview: "Файл доступен для скачивания.",
    noSnippet: "Первоисточник можно открыть по ссылке выше.",
    rules: "Связанные правила", noRules: "С этим источником пока не связано ни одного правила.",
    upload: "Загрузить документ", back: "К источникам",
    uploaded: "Загруженные", forAi: "Для ИИ", name: "Название", tags: "Теги", date: "Добавлен",
    uploadError: "Не удалось загрузить файл. Проверьте формат и размер.",
    uploadSuccess: "Документ добавлен в источники.",
    formats: "MD, TXT, CSV, JSON, PDF, PNG, JPG, WebP, GIF",
    ai: "Учитывать в работе ИИ", aiHint: "Агенты получат текст файла при новых запусках в задачах проекта.",
    previewOnly: "Для ИИ можно включить MD, TXT, CSV и JSON.",
    newTag: "Новый тег", addTag: "Добавить", removeTag: "Удалить тег",
    duplicateTag: "Такой тег уже есть.", tagLimit: "Можно добавить до 8 тегов.",
    addDocumentRule: "Добавить правило из документа", saveRule: "Добавить правило",
    ruleText: "Текст правила", cancel: "Отмена",
    removeDocument: "Удалить документ",
    confirmRemove: "Удалить файл из источников проекта? Связанные правила сохранятся.",
    documentRemoved: "Документ удалён из источников.",
    removeError: "Не удалось удалить документ. Попробуйте ещё раз.",
    metadata: "Свойства документа", projectDocument: "Документ проекта",
  },
  en: {
    title: "Sources", search: "Search sources", all: "All", document: "Documents",
    github: "GitHub", attachment: "Attachments", filters: "Source type",
    empty: "Upload a document to add it to the project’s sources.",
    noMatches: "No sources match your search.",
    loading: "Loading sources…", error: "Some sources could not be loaded.", retry: "Retry",
    openOriginal: "Open original", openSourceTask: "Open source task",
    fileContents: "Document contents", excerpt: "Showing an excerpt of the file.",
    openError: "Could not open the document.", download: "Download", noPreview: "This file is available to download.",
    noSnippet: "Open the original using the link above.",
    rules: "Related rules", noRules: "This source has no linked rules yet.",
    upload: "Upload document", back: "Back to sources",
    uploaded: "Uploaded", forAi: "For AI", name: "Name", tags: "Tags", date: "Added",
    uploadError: "Could not upload the file. Check its format and size.",
    uploadSuccess: "Document added to sources.",
    formats: "MD, TXT, CSV, JSON, PDF, PNG, JPG, WebP, GIF",
    ai: "Include in AI runs", aiHint: "Agents receive the file text in new runs for this project's tasks.",
    previewOnly: "MD, TXT, CSV and JSON files can be included in AI runs.",
    newTag: "New tag", addTag: "Add", removeTag: "Remove tag",
    duplicateTag: "This tag already exists.", tagLimit: "You can add up to 8 tags.",
    addDocumentRule: "Add a rule from this document", saveRule: "Add rule", ruleText: "Rule text", cancel: "Cancel",
    removeDocument: "Delete document",
    confirmRemove: "Delete this file from the project sources? Related rules will stay.",
    documentRemoved: "Document deleted from sources.",
    removeError: "Could not delete the document. Please try again.",
    metadata: "Document properties", projectDocument: "Project document",
  },
};

type Copy = (typeof labels)[keyof typeof labels];
type SourceKind = "document" | "github" | "attachment";
type Source = {
  key: string;
  title: string;
  subtitle: string;
  kind: SourceKind;
  href?: string;
  file?: ContextAttachment | ContextDocument;
  date?: string;
  rules: ProjectRule[];
};

function sourceRows(files: ContextAttachment[], documents: ContextDocument[], repos: string[], rules: ProjectRule[], copy: Copy) {
  const rows = new Map<string, Source>();
  for (const file of documents) {
    rows.set(file.id, {
      key: file.id, title: file.filename, subtitle: copy.projectDocument, kind: "document",
      file, date: file.created_at, rules: [],
    });
  }
  for (const repo of repos) {
    const href = `https://github.com/${repo}`;
    rows.set(href.toLowerCase(), {
      key: href.toLowerCase(), title: repo, kind: "github", subtitle: "github.com", href, rules: [],
    });
  }
  for (const file of files) {
    rows.set(file.id, {
      key: file.id, title: file.filename, subtitle: file.task_title, kind: "attachment", file, date: file.created_at, rules: [],
    });
  }
  for (const rule of rules) {
    if (rule.source_attachment_id) rows.get(rule.source_attachment_id)?.rules.push(rule);
    if (rule.source_document_id) rows.get(rule.source_document_id)?.rules.push(rule);
    if (!rule.source_url) continue;
    const url = new URL(rule.source_url);
    const github = url.hostname === "github.com";
    const path = url.pathname.replace(/\/$/, "");
    const key = github && !url.search && !url.hash ? `https://github.com${path.toLowerCase()}` : url.href;
    const row: Source = rows.get(key) ?? {
      key, title: github ? path.slice(1) || url.hostname : rule.source_task_title || url.hostname,
      subtitle: url.hostname, kind: github ? "github" : "document", href: url.href, rules: [],
    };
    row.rules.push(rule);
    rows.set(key, row);
  }
  return [...rows.values()].sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""));
}

function canReadText(mime?: string) {
  return ["text/plain", "text/markdown", "text/csv", "application/json"].includes(mime ?? "");
}

function FilePreview({ file, productId, copy }: {
  file: ContextAttachment | ContextDocument; productId: string; copy: Copy;
}) {
  const titleId = useId();
  const [url, setUrl] = useState("");
  const textFormat = canReadText(file.mime);
  const technical = file.mime === "text/csv" || file.mime === "application/json";
  const image = file.mime?.startsWith("image/");
  const pdf = file.mime === "application/pdf";
  const hasPreview = textFormat || image || pdf;
  const getBlob = () => "task_id" in file ? attachments.blob(file.task_id, file.id) : contextDocuments.blob(productId, file.id);
  const preview = useQuery({
    queryKey: ["context-file-preview", productId, file.id],
    queryFn: async () => {
      const fileBlob = await getBlob();
      return {
        blob: fileBlob,
        text: textFormat ? await fileBlob.slice(0, 32_000).text() : null,
        truncated: textFormat && fileBlob.size > 32_000,
      };
    },
    enabled: !!hasPreview,
    staleTime: Infinity,
  });
  const download = useMutation({
    mutationFn: async () => {
      const fileBlob = preview.data?.blob ?? await getBlob();
      const fileUrl = URL.createObjectURL(fileBlob);
      const link = window.document.createElement("a");
      link.href = fileUrl;
      link.download = file.filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(fileUrl), 1000);
    },
  });
  const blob = preview.data?.blob;
  useEffect(() => {
    if (!blob || (!image && !pdf)) return;
    const fileUrl = URL.createObjectURL(blob);
    setUrl(fileUrl);
    return () => URL.revokeObjectURL(fileUrl);
  }, [blob, image, pdf]);

  return <section className="qf-source-preview" aria-labelledby={titleId}>
    <div className="qf-source-preview-bar">
      <h4 id={titleId}>{copy.fileContents}</h4>
      <Button variant="secondary" size="sm" type="button" loading={download.isPending}
        onClick={() => download.mutate()}>{copy.download}</Button>
    </div>
    {hasPreview && preview.isPending && <p role="status">{copy.loading}</p>}
    {(preview.isError || download.isError) && <p role="alert">{copy.openError}</p>}
    {!hasPreview && <p>{copy.noPreview}</p>}
    {preview.data?.text !== null && preview.data?.text !== undefined && <>
      <pre className="qf-source-text" data-technical={technical} tabIndex={0}>{preview.data.text}</pre>
      {preview.data.truncated && <p>{copy.excerpt}</p>}
    </>}
    {image && url && <img src={url} alt={file.filename} />}
    {pdf && url && <iframe src={url} title={file.filename} className="qf-source-pdf" />}
  </section>;
}

function DocumentSettings({ file, productId, copy }: { file: ContextDocument; productId: string; copy: Copy }) {
  const { lang } = useLang();
  const client = useQueryClient();
  const [draftTag, setDraftTag] = useState("");
  const tag = draftTag.trim();
  const duplicate = file.tags.some((item) => item.toLowerCase() === tag.toLowerCase());
  const atLimit = file.tags.length >= 8;
  const canAddTag = Boolean(tag) && !duplicate && !atLimit;
  const update = useMutation({
    mutationFn: (body: Partial<Pick<ContextDocument, "tags" | "use_for_ai">>) => contextDocuments.update(productId, file.id, body),
    onSuccess: (updated) => {
      client.setQueryData<ContextDocument[]>(qk.contextDocuments(productId), (documents) =>
        documents?.map((item) => item.id === updated.id ? updated : item));
    },
  });
  const enabled = update.isPending ? update.variables.use_for_ai ?? file.use_for_ai : file.use_for_ai;
  return <section className="qf-document-settings" aria-label={copy.metadata}>
    <label className="qf-document-ai">
      <input type="checkbox" checked={enabled} disabled={!canReadText(file.mime) || update.isPending}
        onChange={(event) => update.mutate({ use_for_ai: event.target.checked })} />
      {copy.ai}
    </label>
    <p>{canReadText(file.mime) ? copy.aiHint : copy.previewOnly}</p>
    <div className="qf-document-tags" role="group" aria-label={copy.tags}>
      {file.tags.length > 0 && <ul aria-label={copy.tags}>
        {file.tags.map((item) => <li key={item}>
          <span>{item}</span>
          <button type="button" disabled={update.isPending} aria-label={`${copy.removeTag} ${item}`}
            onClick={() => update.mutate({ tags: file.tags.filter((value) => value !== item) })}>
            <span aria-hidden="true">×</span>
          </button>
        </li>)}
      </ul>}
      <form onSubmit={(event) => {
        event.preventDefault();
        if (canAddTag && !update.isPending) {
          update.mutate({ tags: [...file.tags, tag] }, {
            onSuccess: () => setDraftTag((current) => current.trim() === tag ? "" : current),
          });
        }
      }}>
        <label className="qf-source-field">
          {copy.newTag}
          <input value={draftTag} maxLength={36} disabled={atLimit} onChange={(event) => setDraftTag(event.target.value)} />
        </label>
        <Button variant="secondary" size="sm" type="submit"
          disabled={!canAddTag || update.isPending}>{copy.addTag}</Button>
      </form>
      {atLimit ? <p>{copy.tagLimit}</p> : duplicate && <p>{copy.duplicateTag}</p>}
    </div>
    {update.isError && <p role="alert">{aiError(aiCopy[lang], update.error)}</p>}
  </section>;
}

function CreateDocumentRule({ document, productId, copy }: { document: ContextDocument; productId: string; copy: Copy }) {
  const { lang } = useLang();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const create = useMutation({
    mutationFn: () => contextDocuments.createRule(productId, document.id, text.trim()),
    onSuccess: (rule) => {
      client.setQueryData<ProjectRule[]>(qk.projectRules(productId), (rules) => [rule, ...(rules ?? [])]);
      void client.invalidateQueries({ queryKey: qk.projectRules(productId) });
      setText("");
      setOpen(false);
    },
  });
  if (!open) return <button className="qf-context-link qf-source-rule-add" type="button"
    onClick={() => setOpen(true)}>{copy.addDocumentRule}</button>;
  return <form className="qf-rule-tasks" onSubmit={(event) => {
    event.preventDefault();
    if (text.trim() && !create.isPending) create.mutate();
  }}>
    <label className="qf-source-field">
      {copy.ruleText}
      <textarea required maxLength={1200} rows={3} value={text} onChange={(event) => setText(event.target.value)} />
    </label>
    <div className="flex flex-wrap gap-2">
      <Button size="sm" type="submit" className="qf-source-action" disabled={!text.trim()} loading={create.isPending}>{copy.saveRule}</Button>
      <Button size="sm" variant="secondary" type="button" disabled={create.isPending}
        onClick={() => { create.reset(); setOpen(false); }}>{copy.cancel}</Button>
    </div>
    {create.isError && <p role="alert">{aiError(aiCopy[lang], create.error)}</p>}
  </form>;
}

function SourceIcon({ kind }: { kind: SourceKind }) {
  return <span className="qf-source-row-icon" aria-hidden="true">
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round">
      {kind === "github" ? <path d="m8 7-5 5 5 5m8-10 5 5-5 5m-2-12-4 14" /> :
        <path d="M6 3h8l4 4v14H6zm8 0v5h4M9 13h6m-6 4h6" />}
    </svg>
  </span>;
}

function RemoveDocument({ file, productId, copy, onRemoved }: {
  file: ContextDocument; productId: string; copy: Copy; onRemoved: () => void;
}) {
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const remove = useMutation({
    mutationFn: () => contextDocuments.remove(productId, file.id),
    onSuccess: () => {
      client.setQueryData<ContextDocument[]>(qk.contextDocuments(productId), (docs) =>
        docs?.filter((item) => item.id !== file.id));
      client.removeQueries({ queryKey: ["context-file-preview", productId, file.id] });
      void client.invalidateQueries({ queryKey: qk.contextDocuments(productId) });
      void client.invalidateQueries({ queryKey: qk.projectRules(productId) });
      onRemoved();
    },
  });

  return <div className="qf-document-remove">
    {confirm ? <>
      <p>{copy.confirmRemove}</p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="danger" loading={remove.isPending}
          onClick={() => remove.mutate()}>{copy.removeDocument}</Button>
        <Button type="button" size="sm" variant="secondary" disabled={remove.isPending}
          onClick={() => { remove.reset(); setConfirm(false); }}>{copy.cancel}</Button>
      </div>
    </> : <button type="button" className="qf-context-link" onClick={() => setConfirm(true)}>
      {copy.removeDocument}
    </button>}
    {remove.isError && <p role="alert">{copy.removeError}</p>}
  </div>;
}

export function ProjectSources({ productId, rules, fullPage, onOpenTask }: {
  productId: string;
  rules: ProjectRule[];
  fullPage: boolean;
  onOpenTask: (id: string) => void;
}) {
  const { lang } = useLang();
  const copy = labels[lang];
  const headingId = useId();
  const client = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [filter, setFilter] = useState<"all" | SourceKind>("all");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState("");
  const [documentRemoved, setDocumentRemoved] = useState(false);
  const files = useQuery({ queryKey: qk.contextAttachments(productId), queryFn: () => projectRules.sources(productId) });
  const repos = useQuery({ queryKey: qk.githubProjectRepositories(productId), queryFn: () => taskGitHub.projectRepositories(productId) });
  const documents = useQuery({ queryKey: qk.contextDocuments(productId), queryFn: () => contextDocuments.list(productId) });
  const upload = useMutation({
    mutationFn: (file: File) => contextDocuments.upload(productId, file),
    onSuccess: (file) => {
      client.setQueryData<ContextDocument[]>(qk.contextDocuments(productId), (docs) => [file, ...(docs ?? [])]);
      void client.invalidateQueries({ queryKey: qk.contextDocuments(productId) });
      setSelected("");
      setFilter("document");
      setSearch("");
      setDocumentRemoved(false);
    },
  });

  const sources = sourceRows(files.data ?? [], documents.data ?? [], repos.data ?? [], rules, copy);
  const open = sources.find((source) => source.key === selected);
  const openFile = open?.file;
  const openDocument = openFile && "use_for_ai" in openFile ? openFile : undefined;
  const originTaskId = openFile && "task_id" in openFile ? openFile.task_id : undefined;
  const terms = search.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const visible = sources.filter((source) => {
    const tags = source.file && "tags" in source.file ? source.file.tags : [];
    const haystack = [source.title, source.subtitle, source.href, ...tags, ...source.rules.map((rule) => rule.text)]
      .join(" ").toLowerCase();
    return (filter === "all" || source.kind === filter) && terms.every((term) => haystack.includes(term));
  });
  const queries = [files, repos, documents];
  const waiting = queries.some((query) => query.isPending);
  const failed = queries.some((query) => query.isError);
  const dateFormatter = new Intl.DateTimeFormat(lang, { dateStyle: "medium" });
  const Heading = fullPage ? "h2" : "h3";

  return <section aria-labelledby={headingId} className="qf-sources">
    <Heading id={headingId}>{copy.title}</Heading>
    <div className="qf-source-library">
      <div className="qf-source-toolbar">
        {open ? <button className="qf-source-back" type="button" onClick={() => setSelected("")}>← {copy.back}</button> :
          <input type="search" aria-label={copy.search} placeholder={copy.search} value={search}
            onChange={(event) => setSearch(event.target.value)} />}
        <Button type="button" size="sm" className="qf-source-action" loading={upload.isPending}
          onClick={() => { upload.reset(); inputRef.current?.click(); }} title={copy.formats}>
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M12 16V4m-4 4 4-4 4 4M4 16v4h16v-4" />
          </svg>
          {copy.upload}
        </Button>
        <input ref={inputRef} type="file" hidden accept=".md,.txt,.csv,.json,.pdf,.png,.jpg,.jpeg,.webp,.gif"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) upload.mutate(file);
          }} />
      </div>
      {upload.isError && <p className="qf-source-message" role="alert">{copy.uploadError}</p>}
      {upload.isSuccess && !open && <p className="qf-source-message" role="status">{copy.uploadSuccess}</p>}
      {documentRemoved && !open && <p className="qf-source-message" role="status">{copy.documentRemoved}</p>}
      {open ? <article className="qf-source-detail" aria-label={open.title}>
        <div className="qf-source-properties">
          <header className="qf-source-detail-head">
            <SourceIcon kind={open.kind} />
            <div className="min-w-0">
              <h4>{open.title}</h4>
              <p>{open.subtitle}</p>
            </div>
          </header>
          {open.href && <a className="qf-context-link" href={open.href} target="_blank" rel="noreferrer">{copy.openOriginal}</a>}
          {originTaskId && <button className="qf-context-link" type="button"
            onClick={() => onOpenTask(originTaskId)}>{copy.openSourceTask}</button>}
          {openDocument && <DocumentSettings key={`settings-${openDocument.id}`} file={openDocument} productId={productId} copy={copy} />}
          <section className="qf-source-rules" aria-label={copy.rules}>
            <h4>{copy.rules}</h4>
            {open.rules.length ? <ul className="space-y-2">
              {open.rules.map((rule) => <li key={rule.id} className="qf-source-rule">
                <p>{rule.text}</p>
                <RuleTaskLinksDisclosure productId={productId} rule={rule} onOpenTask={onOpenTask} />
                <ProjectRuleStateButton productId={productId} rule={rule} />
              </li>)}
            </ul> : <p>{copy.noRules}</p>}
            {openDocument && <CreateDocumentRule key={openDocument.id} document={openDocument} productId={productId} copy={copy} />}
          </section>
          {openDocument && <RemoveDocument key={`remove-${openDocument.id}`} file={openDocument} productId={productId}
            copy={copy} onRemoved={() => { upload.reset(); setSelected(""); setDocumentRemoved(true); }} />}
        </div>
        {openFile ? <FilePreview key={open.key} file={openFile} productId={productId} copy={copy} /> :
          <div className="qf-source-preview"><p>{copy.noSnippet}</p></div>}
      </article> : <div className="qf-sources-layout">
        <aside className="qf-source-filters" aria-label={copy.filters}>
          {(["all", "document", "github", "attachment"] as const).map((kind) =>
            <button type="button" key={kind} aria-pressed={kind === filter} onClick={() => setFilter(kind)}>
              <span>{copy[kind]}</span><span>{kind === "all" ? sources.length : sources.filter((row) => row.kind === kind).length}</span>
            </button>)}
        </aside>
        <div className="qf-source-browser">
          <dl className="qf-source-counts">
            <div><dd>{documents.data?.length ?? 0}</dd><dt>{copy.uploaded}</dt></div>
            <div><dd>{documents.data?.filter((item) => item.use_for_ai).length ?? 0}</dd><dt>{copy.forAi}</dt></div>
          </dl>
          {waiting && <p role="status">{copy.loading}</p>}
          {failed && <p role="alert">{copy.error}{" "}
            <button type="button" className="qf-context-link"
              onClick={() => queries.filter((query) => query.isError).forEach((query) => void query.refetch())}>{copy.retry}</button>
          </p>}
          {visible.length ? <div className="qf-source-table-wrap">
            <table className="qf-source-table">
              <thead><tr><th scope="col">{copy.name}</th><th scope="col">{copy.tags}</th><th scope="col">{copy.date}</th></tr></thead>
              <tbody>{visible.map((row) => {
                const doc = row.file && "use_for_ai" in row.file ? row.file : undefined;
                const date = row.date ? new Date(row.date) : undefined;
                return <tr key={row.key}>
                  <td><button className="qf-source-row" type="button" onClick={() => setSelected(row.key)}>
                    <SourceIcon kind={row.kind} />
                    <span className="qf-source-row-text"><strong>{row.title}</strong><small>{row.subtitle}</small></span>
                  </button></td>
                  <td><div className="qf-source-tags">
                    {doc?.use_for_ai && <span data-ai="true">{copy.forAi}</span>}
                    {doc?.tags.map((tag) => <span key={tag}>{tag}</span>)}
                    {!doc?.tags.length && !doc?.use_for_ai && <span className="qf-source-none">—</span>}
                  </div></td>
                  <td>{date && Number.isFinite(date.getTime()) ? <time dateTime={row.date}>{dateFormatter.format(date)}</time> : "—"}</td>
                </tr>;
              })}</tbody>
            </table>
          </div> : !waiting && <p role="status">{sources.length ? copy.noMatches : copy.empty}</p>}
        </div>
      </div>}
    </div>
  </section>;
}
