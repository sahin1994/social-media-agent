/** The post as a document of paragraphs, and back to exactly the same text.
 *
 * A place in the document is the place in the text plus one. sentences.test.ts proves it. */
import { type Node, type Schema, Slice } from "@tiptap/pm/model";

export const toText = (doc: Node): string => doc.textBetween(0, doc.content.size, "\n\n", "\n");

export function toDocument(schema: Schema, text: string): Node {
  const paragraphs = text.replace(/\r\n?/g, "\n").split("\n\n").map((part) =>
    schema.node("paragraph", null, part.split("\n").flatMap((line, i) => [
      ...(i > 0 ? [schema.node("hardBreak")] : []),
      ...(line ? [schema.text(line)] : []),
    ])),
  );
  return schema.node("doc", null, paragraphs);
}

/** Pasted text without its formatting. Its first and last part join the paragraph around it. */
export const toSlice = (schema: Schema, text: string): Slice => new Slice(toDocument(schema, text).content, 1, 1);
