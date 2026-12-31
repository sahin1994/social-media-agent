/** The text field in which the post is written: plain paragraphs, with the results as colors. */
import { Editor, Extension } from "@tiptap/core";
import { Document } from "@tiptap/extension-document";
import { HardBreak } from "@tiptap/extension-hard-break";
import { Paragraph } from "@tiptap/extension-paragraph";
import { Text } from "@tiptap/extension-text";
import { UndoRedo } from "@tiptap/extensions";
import { redoDepth, undoDepth } from "@tiptap/pm/history";
import { EditorState, TextSelection } from "@tiptap/pm/state";
import { type RefObject, useEffect, useRef, useState } from "react";
import type { Claim } from "../api";
import { toDocument, toSlice } from "./document";
import { paint, painted, repaint, type Room } from "./paint";
import type { Marked } from "./sentences";

/** What the cursor or the selection stands on. */
export interface Place {
  sentences: number[];
  words: string; // a selected part of one sentence
}

interface Seen {
  text: string;
  marked: Marked[];
  place: Place;
  canUndo: boolean; // typing that was not saved
  canRedo: boolean;
}

export interface Desk extends Seen {
  host: RefObject<HTMLDivElement | null>;
  editor: Editor | null;
  /** Shows another text. The typing before cannot be undone after this. */
  take: (text: string) => void;
  /** Places in the text, not in the document. */
  select: (from: number, to?: number) => void;
  keepRoom: (rooms: Room[]) => void;
}

/** "undo" and "redo" come only when there is no typing left for them. */
export type Key = "check" | "menu" | "undo" | "redo";

interface Options {
  text: string;
  claims: Claim[];
  editable: boolean;
  onKey: (key: Key) => void;
}

const Lines = HardBreak.extend({
  addKeyboardShortcuts() {
    return { "Shift-Enter": () => this.editor.commands.setHardBreak() }; // Cmd+Enter checks
  },
});

export function useDesk(options: Options): Desk {
  const host = useRef<HTMLDivElement>(null);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [seen, setSeen] = useState<Seen>(() => ({ text: options.text, marked: [], place: { sentences: [], words: "" }, canUndo: false, canRedo: false }));
  const newest = useRef(options);
  newest.current = options;

  useEffect(() => {
    const made = open(host.current!, () => newest.current, (editor) => setSeen(look(editor.state)));
    setEditor(made);
    setSeen(look(made.state));
    return () => {
      made.destroy();
      setEditor(null);
    };
  }, []);

  useEffect(() => {
    if (editor) editor.view.dispatch(repaint(editor.state, { claims: options.claims }));
  }, [editor, options.claims]);
  useEffect(() => {
    if (editor && editor.isEditable !== options.editable) editor.setEditable(options.editable, false);
  }, [editor, options.editable]);

  return {
    ...seen, host, editor,
    take(text) {
      if (!editor) return;
      const { state, view } = editor;
      const doc = toDocument(state.schema, text);
      const at = same(seen.text, text, state.selection.head - 1) + 1;
      view.updateState(EditorState.create({ doc, plugins: state.plugins, selection: TextSelection.near(doc.resolve(Math.min(at, doc.content.size))) }));
      view.dispatch(repaint(view.state, {})); // tells the screen
    },
    select(from, to = from) {
      if (!editor) return;
      const { doc, tr } = editor.state;
      editor.view.dispatch(tr.setSelection(TextSelection.between(doc.resolve(from + 1), doc.resolve(to + 1))));
    },
    keepRoom(rooms) {
      if (editor && JSON.stringify(painted(editor.state).rooms) !== JSON.stringify(rooms)) editor.view.dispatch(repaint(editor.state, { rooms }));
    },
  };
}

function open(host: HTMLElement, options: () => Options, onChange: (editor: Editor) => void): Editor {
  const Keys = Extension.create({
    name: "keys",
    priority: 1000,
    addKeyboardShortcuts() {
      const tell = (key: Key) => () => (options().onKey(key), true);
      const back = () => (undoDepth(this.editor.state) > 0 ? this.editor.commands.undo() : tell("undo")());
      const again = () => (redoDepth(this.editor.state) > 0 ? this.editor.commands.redo() : tell("redo")());
      return { "Mod-Enter": tell("check"), "Mod-k": tell("menu"), "Mod-z": back, "Shift-Mod-z": again, "Mod-y": again };
    },
    addProseMirrorPlugins: () => [paint(() => options().claims)],
  });
  const editor = new Editor({
    element: host,
    injectCSS: false, // the page allows only its own style file
    extensions: [Document, Paragraph, Text, Lines, UndoRedo, Keys],
    editable: options().editable,
    editorProps: {
      attributes: { "aria-label": "The text of the post", "aria-multiline": "true", role: "textbox", class: "text" },
      handleDOMEvents: {
        paste(view, event) {
          const text = event.clipboardData?.getData("text/plain");
          if (!text || !view.editable) return false;
          event.preventDefault();
          view.dispatch(view.state.tr.replaceSelection(toSlice(view.state.schema, text)).setMeta("paste", true).scrollIntoView());
          return true;
        },
      },
    },
    onTransaction: ({ editor }) => onChange(editor),
  });
  const { view, state } = editor;
  const doc = toDocument(state.schema, options().text);
  view.updateState(EditorState.create({ doc, plugins: state.plugins }));
  return editor;
}

function look(state: EditorState): Seen {
  const { text, marked, here } = painted(state);
  const { from, to } = state.selection;
  const only = here.length === 1 ? marked[here[0]!]! : undefined;
  const words = only ? text.slice(Math.max(only.from, from - 1), Math.min(only.to, to - 1)) : "";
  return {
    text, marked,
    place: { sentences: here, words: only && words.trim() !== only.text ? words.trim() : "" },
    canUndo: undoDepth(state) > 0,
    canRedo: redoDepth(state) > 0,
  };
}

/** Where a place of the old text is in the new one: still in its sentence, or where the change is. */
function same(old: string, now: string, at: number): number {
  let start = 0;
  while (start < old.length && start < now.length && old[start] === now[start]) start++;
  if (at <= start) return at;
  let end = 0;
  while (end < old.length - start && end < now.length - start && old.at(-1 - end) === now.at(-1 - end)) end++;
  return at >= old.length - end ? at + now.length - old.length : start;
}
