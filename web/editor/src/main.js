// CodeMirror-6-Editor für kernel-lab: VS-Code-Dark+-Optik, C-Highlighting,
// Kernel-Autovervollständigung, Fehlermarkierungen. Wird mit esbuild zu
// ../vendor/editor.js gebündelt (globale Variable "KEditor").
import { EditorState, Compartment } from "@codemirror/state";
import {
  EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter,
  drawSelection, highlightSpecialChars, scrollPastEnd,
} from "@codemirror/view";
import {
  defaultKeymap, history, historyKeymap, indentWithTab, undo, redo,
  indentMore, indentLess, toggleComment,
} from "@codemirror/commands";
import {
  syntaxHighlighting, HighlightStyle, indentOnInput, bracketMatching,
  foldGutter, foldKeymap, indentUnit, syntaxTree,
} from "@codemirror/language";
import {
  autocompletion, completionKeymap, closeBrackets, closeBracketsKeymap,
  snippetCompletion, completeAnyWord,
} from "@codemirror/autocomplete";
import { searchKeymap, highlightSelectionMatches, openSearchPanel } from "@codemirror/search";
import { lintGutter, lintKeymap, setDiagnostics } from "@codemirror/lint";
import { cpp } from "@codemirror/lang-cpp";
import { tags as t } from "@lezer/highlight";

// ---------------------------------------------------------------- Theme ---
const theme = EditorView.theme({
  "&": { color: "#d4d4d4", backgroundColor: "#1e1e1e", height: "100%" },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": {
    fontFamily: "ui-monospace, 'SF Mono', Menlo, Consolas, 'DejaVu Sans Mono', monospace",
    fontSize: "var(--ed-fs, 15px)", lineHeight: "1.55", overflow: "auto",
  },
  ".cm-content": { caretColor: "#aeafad", padding: "6px 0" },
  ".cm-line": { padding: "0 8px 0 6px" },
  ".cm-cursor, .cm-dropCursor": { borderLeftColor: "#aeafad", borderLeftWidth: "2px" },
  "&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection":
    { backgroundColor: "#264f78" },
  ".cm-activeLine": { backgroundColor: "#ffffff0a" },
  ".cm-gutters": { backgroundColor: "#1e1e1e", color: "#6e7681", border: "none" },
  ".cm-lineNumbers .cm-gutterElement": { padding: "0 10px 0 8px", minWidth: "2.4em" },
  ".cm-activeLineGutter": { backgroundColor: "#ffffff0a", color: "#c6c6c6" },
  ".cm-foldGutter .cm-gutterElement": { padding: "0 4px", cursor: "pointer", color: "#8a8f98" },
  ".cm-foldPlaceholder": { backgroundColor: "#3a3d41", border: "none", color: "#cccccc", padding: "0 6px", borderRadius: "4px" },
  "&.cm-focused .cm-matchingBracket": { backgroundColor: "#0064001a", outline: "1px solid #888888" },
  "&.cm-focused .cm-nonmatchingBracket": { backgroundColor: "#f4474733" },
  ".cm-selectionMatch": { backgroundColor: "#3a3d41" },
  ".cm-searchMatch": { backgroundColor: "#515c6a", outline: "1px solid #74879f" },
  ".cm-searchMatch.cm-searchMatch-selected": { backgroundColor: "#613214" },
  // Tooltips + Autovervollständigung
  ".cm-tooltip": { backgroundColor: "#252526", border: "1px solid #454545", color: "#cccccc", borderRadius: "6px" },
  ".cm-tooltip-autocomplete > ul": { fontFamily: "inherit", maxHeight: "14em" },
  ".cm-tooltip-autocomplete > ul > li": { padding: "5px 8px" },
  ".cm-tooltip-autocomplete > ul > li[aria-selected]": { backgroundColor: "#04395e", color: "#ffffff" },
  ".cm-completionDetail": { color: "#8a8f98", fontStyle: "normal", marginLeft: "1em" },
  ".cm-completionMatchedText": { color: "#18a3ff", textDecoration: "none", fontWeight: "600" },
  ".cm-completionInfo": { padding: "6px 10px" },
  // Fehler / Warnungen
  ".cm-lintRange-error": { backgroundImage: "none", textDecoration: "underline wavy #f14c4c", textUnderlineOffset: "3px" },
  ".cm-lintRange-warning": { backgroundImage: "none", textDecoration: "underline wavy #cca700", textUnderlineOffset: "3px" },
  ".cm-lint-marker": { width: "0.9em", height: "0.9em" },
  ".cm-diagnostic": { padding: "4px 8px", borderLeft: "4px solid #f14c4c", marginLeft: 0 },
  ".cm-diagnostic-warning": { borderLeftColor: "#cca700" },
  // Suchleiste
  ".cm-panels": { backgroundColor: "#252526", color: "#cccccc", borderColor: "#3c3c3c" },
  ".cm-panels.cm-panels-top": { borderBottom: "1px solid #3c3c3c" },
  ".cm-panel.cm-search": { padding: "8px 34px 8px 8px", display: "flex", flexWrap: "wrap", gap: "6px", alignItems: "center", position: "relative" },
  ".cm-panel.cm-search br": { display: "none" },
  ".cm-panel.cm-search input, .cm-panel.cm-search button": {
    fontSize: "15px", minHeight: "36px", borderRadius: "6px", border: "1px solid #3c3c3c",
    backgroundColor: "#3c3c3c", color: "#cccccc", margin: 0,
  },
  ".cm-panel.cm-search input[type=text]": { flex: "1 1 8em", minWidth: "6em", padding: "0 8px" },
  ".cm-panel.cm-search button": { padding: "0 10px", backgroundImage: "none" },
  ".cm-panel.cm-search label": { fontSize: "13px", display: "inline-flex", alignItems: "center", gap: "4px" },
  ".cm-panel.cm-search [name=close]": { position: "absolute", top: "6px", right: "6px", width: "30px", padding: 0, backgroundColor: "transparent", border: "none", fontSize: "22px", color: "#cccccc" },
}, { dark: true });

const highlight = HighlightStyle.define([
  { tag: [t.keyword, t.modifier, t.operatorKeyword, t.self, t.bool, t.null], color: "#569cd6" },
  { tag: [t.controlKeyword, t.moduleKeyword], color: "#c586c0" },
  { tag: [t.typeName, t.className, t.namespace, t.standard(t.typeName)], color: "#4ec9b0" },
  { tag: [t.string, t.special(t.string)], color: "#ce9178" },
  { tag: [t.number, t.integer, t.float], color: "#b5cea8" },
  { tag: [t.comment, t.lineComment, t.blockComment], color: "#6a9955" },
  { tag: [t.function(t.variableName), t.function(t.propertyName)], color: "#dcdcaa" },
  { tag: [t.variableName, t.propertyName, t.definition(t.variableName), t.labelName], color: "#9cdcfe" },
  { tag: [t.macroName, t.constant(t.variableName)], color: "#4fc1ff" },
  { tag: [t.processingInstruction, t.meta], color: "#c586c0" },
  { tag: t.special(t.string), color: "#d7ba7d" },
  { tag: t.escape, color: "#d7ba7d" },
  { tag: [t.operator, t.punctuation, t.bracket, t.derefOperator], color: "#d4d4d4" },
  { tag: t.invalid, color: "#f44747" },
]);

// ------------------------------------------- Kernel-Autovervollständigung ---
const sn = (tpl, label, detail, info) =>
  snippetCompletion(tpl, { label, detail, type: "function", info });
const kw = (label, type = "keyword", detail) => ({ label, type, detail });

const ITEMS = [
  // Ausgabe / Logging
  sn('pr_info("${}\\n");', "pr_info", "Meldung (INFO)"),
  sn('pr_err("${}\\n");', "pr_err", "Fehlermeldung"),
  sn('pr_warn("${}\\n");', "pr_warn", "Warnung"),
  sn('pr_debug("${}\\n");', "pr_debug", "Debug (nur mit DEBUG)"),
  sn('printk(KERN_INFO "${}\\n");', "printk", "Kernel-Log"),
  sn('dev_info(${dev}, "${}\\n");', "dev_info", "Geräte-Meldung"),
  // Modul-Rahmen
  sn("module_init(${fn});", "module_init", "Einstiegspunkt"),
  sn("module_exit(${fn});", "module_exit", "Ausstiegspunkt"),
  sn('MODULE_LICENSE("GPL");', "MODULE_LICENSE", "Lizenz"),
  sn('MODULE_AUTHOR("${}");', "MODULE_AUTHOR", "Autor"),
  sn('MODULE_DESCRIPTION("${}");', "MODULE_DESCRIPTION", "Beschreibung"),
  sn("module_param(${name}, ${int}, ${0444});", "module_param", "Modulparameter"),
  sn('MODULE_PARM_DESC(${name}, "${}");', "MODULE_PARM_DESC", "Parameter-Doku"),
  sn("EXPORT_SYMBOL(${sym});", "EXPORT_SYMBOL", "Symbol exportieren"),
  // Speicher
  sn("kmalloc(${size}, GFP_KERNEL)", "kmalloc", "Speicher reservieren"),
  sn("kzalloc(${size}, GFP_KERNEL)", "kzalloc", "Speicher (genullt)"),
  sn("kcalloc(${n}, ${size}, GFP_KERNEL)", "kcalloc", "Array (genullt)"),
  sn("kfree(${ptr});", "kfree", "Speicher freigeben"),
  sn("vmalloc(${size})", "vmalloc", "großer Speicher"),
  sn("vfree(${ptr});", "vfree", "vmalloc freigeben"),
  sn("kstrdup(${s}, GFP_KERNEL)", "kstrdup", "String kopieren"),
  // Zeit / Warten
  sn("msleep(${ms});", "msleep", "schlafen (ms)"),
  sn("udelay(${us});", "udelay", "busy-wait (µs)"),
  sn("ktime_get()", "ktime_get", "monotone Zeit"),
  sn("jiffies_to_msecs(${j})", "jiffies_to_msecs", "jiffies → ms"),
  sn("timer_setup(${timer}, ${cb}, 0);", "timer_setup", "Timer einrichten"),
  sn("mod_timer(${timer}, jiffies + msecs_to_jiffies(${ms}));", "mod_timer", "Timer setzen"),
  sn("del_timer_sync(${timer});", "del_timer_sync", "Timer löschen"),
  // Sperren
  sn("mutex_lock(${m});", "mutex_lock", "Mutex sperren"),
  sn("mutex_unlock(${m});", "mutex_unlock", "Mutex freigeben"),
  sn("DEFINE_MUTEX(${name});", "DEFINE_MUTEX", "Mutex definieren"),
  sn("spin_lock(${l});", "spin_lock", "Spinlock"),
  sn("spin_unlock(${l});", "spin_unlock", "Spinlock frei"),
  sn("spin_lock_irqsave(${l}, ${flags});", "spin_lock_irqsave", "Spinlock + IRQ"),
  sn("spin_unlock_irqrestore(${l}, ${flags});", "spin_unlock_irqrestore", "Spinlock frei + IRQ"),
  // Zeichengeräte / User-Space
  sn("register_chrdev(${0}, ${\"name\"}, &${fops})", "register_chrdev", "Zeichengerät"),
  sn("unregister_chrdev(${major}, ${\"name\"});", "unregister_chrdev", "Zeichengerät weg"),
  sn("copy_to_user(${to}, ${from}, ${n})", "copy_to_user", "Kernel → User"),
  sn("copy_from_user(${to}, ${from}, ${n})", "copy_from_user", "User → Kernel"),
  sn("simple_read_from_buffer(${to}, ${count}, ${ppos}, ${from}, ${len})", "simple_read_from_buffer", "read()-Helfer"),
  sn("proc_create(${\"name\"}, 0444, NULL, &${pops})", "proc_create", "/proc-Eintrag"),
  sn("remove_proc_entry(${\"name\"}, NULL);", "remove_proc_entry", "/proc-Eintrag weg"),
  sn("seq_printf(${m}, \"${}\\n\");", "seq_printf", "seq_file-Ausgabe"),
  sn("snprintf(${buf}, ${size}, \"${}\", ${args})", "snprintf", "formatieren"),
  // Listen / Makros
  sn("LIST_HEAD(${name});", "LIST_HEAD", "Liste definieren"),
  sn("INIT_LIST_HEAD(${list});", "INIT_LIST_HEAD", "Liste initialisieren"),
  sn("list_add_tail(${new}, ${head});", "list_add_tail", "hinten anfügen"),
  sn("list_for_each_entry(${pos}, ${head}, ${member})", "list_for_each_entry", "Schleife über Liste"),
  sn("container_of(${ptr}, ${type}, ${member})", "container_of", "Elternstruktur"),
  sn("ARRAY_SIZE(${arr})", "ARRAY_SIZE", "Elementzahl"),
  sn("IS_ERR(${ptr})", "IS_ERR", "Fehlerzeiger?"),
  sn("PTR_ERR(${ptr})", "PTR_ERR", "Zeiger → Fehlercode"),
  sn("ERR_PTR(${err})", "ERR_PTR", "Fehlercode → Zeiger"),
  sn("WARN_ON(${cond});", "WARN_ON", "Warnung bei Bedingung"),
  sn("BUG_ON(${cond});", "BUG_ON", "Absturz bei Bedingung"),
  sn("min(${a}, ${b})", "min", "Minimum"),
  sn("max(${a}, ${b})", "max", "Maximum"),
  // Ganze Gerüste
  snippetCompletion(
    '#include <linux/init.h>\n#include <linux/module.h>\n#include <linux/kernel.h>\n\nstatic int __init ${name}_init(void)\n{\n\tpr_info("${name}: geladen\\n");\n\treturn 0;\n}\n\nstatic void __exit ${name}_exit(void)\n{\n\tpr_info("${name}: entladen\\n");\n}\n\nmodule_init(${name}_init);\nmodule_exit(${name}_exit);\n\nMODULE_LICENSE("GPL");\n',
    { label: "modul", detail: "komplettes Modul-Gerüst", type: "text", boost: -1 }),
  snippetCompletion(
    "static int __init ${name}_init(void)\n{\n\t${}\n\treturn 0;\n}",
    { label: "initfn", detail: "__init-Funktion", type: "text" }),
  snippetCompletion(
    "static void __exit ${name}_exit(void)\n{\n\t${}\n}",
    { label: "exitfn", detail: "__exit-Funktion", type: "text" }),
  snippetCompletion(
    "static const struct file_operations ${name}_fops = {\n\t.owner = THIS_MODULE,\n\t.read = ${name}_read,\n\t.write = ${name}_write,\n\t.open = ${name}_open,\n\t.release = ${name}_release,\n};",
    { label: "fops", detail: "struct file_operations", type: "text" }),
  snippetCompletion("for (${i} = 0; ${i} < ${n}; ${i}++) {\n\t${}\n}", { label: "for", detail: "for-Schleife", type: "text" }),
  snippetCompletion("if (${cond}) {\n\t${}\n}", { label: "if", detail: "if-Block", type: "text" }),
  snippetCompletion("while (${cond}) {\n\t${}\n}", { label: "while", detail: "while-Schleife", type: "text" }),
  snippetCompletion("switch (${expr}) {\ncase ${val}:\n\t${}\n\tbreak;\ndefault:\n\tbreak;\n}", { label: "switch", detail: "switch-Block", type: "text" }),
  // Konstanten / Fehlercodes
  ...["GFP_KERNEL", "GFP_ATOMIC", "THIS_MODULE", "HZ", "NULL", "KERN_INFO", "KERN_ERR", "KERN_WARNING"]
    .map(l => kw(l, "constant")),
  ...["EINVAL", "ENOMEM", "ENODEV", "EBUSY", "EIO", "EFAULT", "EPERM", "ENOENT", "EAGAIN", "ENOTTY"]
    .map(l => kw(l, "constant", "Fehlercode (negativ zurückgeben)")),
  // Typen
  ...["u8", "u16", "u32", "u64", "s8", "s16", "s32", "s64", "size_t", "ssize_t", "loff_t", "bool", "uint8_t", "uint32_t", "uint64_t"]
    .map(l => kw(l, "type")),
  ...["struct file", "struct inode", "struct file_operations", "struct list_head", "struct timer_list", "struct mutex", "struct device", "struct proc_ops"]
    .map(l => kw(l, "class")),
  // C-Schlüsselwörter
  ...["static", "const", "void", "int", "unsigned", "long", "short", "char", "struct", "enum", "union", "typedef",
      "return", "break", "continue", "else", "do", "goto", "sizeof", "volatile", "inline", "extern",
      "__init", "__exit", "__user", "__iomem", "__always_inline"].map(l => kw(l)),
];

const HEADERS = [
  "linux/init.h", "linux/module.h", "linux/kernel.h", "linux/fs.h", "linux/slab.h", "linux/vmalloc.h",
  "linux/uaccess.h", "linux/cdev.h", "linux/device.h", "linux/types.h", "linux/errno.h", "linux/string.h",
  "linux/list.h", "linux/mutex.h", "linux/spinlock.h", "linux/sched.h", "linux/jiffies.h", "linux/timer.h",
  "linux/delay.h", "linux/ktime.h", "linux/hrtimer.h", "linux/workqueue.h", "linux/kthread.h", "linux/interrupt.h",
  "linux/proc_fs.h", "linux/seq_file.h", "linux/miscdevice.h", "linux/kobject.h", "linux/sysfs.h",
  "linux/moduleparam.h", "linux/printk.h", "linux/random.h", "linux/atomic.h", "linux/irqflags.h",
  "linux/version.h", "linux/utsname.h", "linux/ioport.h", "linux/io.h", "linux/platform_device.h",
];

function inCommentOrString(state, pos) {
  for (let n = syntaxTree(state).resolveInner(pos, -1); n; n = n.parent) {
    if (/Comment|String|Char/.test(n.name)) return true;
  }
  return false;
}

function kernelSource(ctx) {
  const inc = ctx.matchBefore(/#\s*include\s*<[\w\/.\-]*/);
  if (inc) {
    const from = inc.from + inc.text.indexOf("<") + 1;
    return {
      from, validFor: /^[\w\/.\-]*$/,
      options: HEADERS.map(h => ({ label: h, type: "namespace", apply: h + ">" })),
    };
  }
  const w = ctx.matchBefore(/[A-Za-z_]\w*/);
  if (!w || (w.from === w.to && !ctx.explicit)) return null;
  if (inCommentOrString(ctx.state, ctx.pos)) return null;
  return { from: w.from, options: ITEMS, validFor: /^\w*$/ };
}

// --------------------------------------------------------------- Editor ---
export function create(parent, opts = {}) {
  const wrapC = new Compartment();
  let wrap = !!opts.wrap;
  const cb = {
    change: opts.onChange || (() => {}), cursor: opts.onCursor || (() => {}),
    save: opts.onSave || (() => {}), run: opts.onRun || (() => {}),
  };

  const extensions = () => [
    lineNumbers(),
    highlightActiveLineGutter(),
    foldGutter({ openText: "⌄", closedText: "›" }),
    lintGutter(),
    highlightSpecialChars(),
    history(),
    drawSelection(),
    EditorState.allowMultipleSelections.of(true),
    indentOnInput(),
    indentUnit.of("\t"),
    EditorState.tabSize.of(4),
    bracketMatching(),
    closeBrackets(),
    autocompletion({ override: [kernelSource, completeAnyWord], maxRenderedOptions: 40 }),
    highlightActiveLine(),
    highlightSelectionMatches(),
    scrollPastEnd(),
    cpp(),
    theme,
    syntaxHighlighting(highlight),
    wrapC.of(wrap ? EditorView.lineWrapping : []),
    EditorView.contentAttributes.of({
      autocapitalize: "off", autocorrect: "off", spellcheck: "false", autocomplete: "off",
      "aria-label": "Quelltext",
    }),
    keymap.of([
      { key: "Mod-s", preventDefault: true, run: () => { cb.save(); return true; } },
      { key: "Mod-Enter", preventDefault: true, run: () => { cb.run(); return true; } },
      ...closeBracketsKeymap, ...completionKeymap, ...searchKeymap, ...foldKeymap,
      ...historyKeymap, ...lintKeymap, indentWithTab, ...defaultKeymap,
    ]),
    EditorView.updateListener.of(u => {
      if (u.docChanged) cb.change();
      if (u.docChanged || u.selectionSet) {
        const sel = u.state.selection.main, line = u.state.doc.lineAt(sel.head);
        cb.cursor(line.number, sel.head - line.from + 1, Math.abs(sel.to - sel.from), u.state.doc.lines);
      }
    }),
  ];

  const mkState = doc => EditorState.create({ doc, extensions: extensions() });
  const view = new EditorView({ state: mkState(opts.doc || ""), parent });
  if (opts.fontSize) parent.style.setProperty("--ed-fs", opts.fontSize + "px");

  const run = cmd => { cmd(view); view.focus(); };
  return {
    getValue: () => view.state.doc.toString(),
    // setzt Text UND Undo-Verlauf zurück (neue Datei = neuer Verlauf)
    setValue(text) {
      view.setState(mkState(text)); view.scrollDOM.scrollTop = 0;
      cb.cursor(1, 1, 0, view.state.doc.lines);       // Statusleiste auffrischen
    },
    // back > 0: Cursor danach um so viele Zeichen zurück (z. B. in ein Klammerpaar)
    insert(text, back = 0) {
      view.dispatch(view.state.replaceSelection(text), { scrollIntoView: true, userEvent: "input" });
      if (back) view.dispatch({ selection: { anchor: view.state.selection.main.head - back } });
      view.focus();
    },
    hasSelection: () => !view.state.selection.main.empty,
    undo: () => run(undo), redo: () => run(redo),
    indentMore: () => run(indentMore), indentLess: () => run(indentLess),
    toggleComment: () => run(toggleComment),
    find: () => { openSearchPanel(view); },
    focus: () => view.focus(),
    setFontSize(px) { parent.style.setProperty("--ed-fs", px + "px"); view.requestMeasure(); },
    setWrap(on) {
      wrap = !!on;
      view.dispatch({ effects: wrapC.reconfigure(wrap ? EditorView.lineWrapping : []) });
    },
    goTo(line, col = 1) {
      const doc = view.state.doc, l = doc.line(Math.min(Math.max(1, line), doc.lines));
      const pos = Math.min(l.from + Math.max(0, col - 1), l.to);
      view.dispatch({ selection: { anchor: pos }, effects: EditorView.scrollIntoView(pos, { y: "center" }) });
      view.focus();
    },
    // diags: [{line, col, severity: "error"|"warning"|"info", message}]
    setDiagnostics(diags) {
      const doc = view.state.doc;
      const list = diags.filter(d => d.line >= 1 && d.line <= doc.lines).map(d => {
        const l = doc.line(d.line);
        let from = Math.min(l.from + Math.max(0, (d.col || 1) - 1), l.to);
        const m = /^[\w]+/.exec(doc.sliceString(from, l.to));
        let to = m ? from + m[0].length : Math.min(from + 1, l.to);
        if (to <= from) { from = l.from; to = Math.max(l.to, l.from); }   // leere Zeile: ganze Zeile
        return { from, to, severity: d.severity || "error", message: d.message };
      });
      view.dispatch(setDiagnostics(view.state, list));
    },
    clearDiagnostics() { view.dispatch(setDiagnostics(view.state, [])); },
    view,
  };
}
