/** What is being analysed: a file picked from this PC, or a stored document the person may download. */
export type Source = File | { id: string; name: string };
export const addSource = (form: FormData, source: Source) =>
  source instanceof File ? form.append("file", source) : form.append("document_id", source.id);
export const keyOf = (source: Source) => source instanceof File ? `${source.name} ${source.lastModified}` : source.id;

export const show = (v: number) => v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
export const cell = "border-b border-slate-200 px-2 py-1 text-left";
export const small = "!px-1 !py-0.5 !text-xs";
