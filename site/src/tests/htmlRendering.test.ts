import fs from "node:fs";
import path from "node:path";

import {NodeTypes, parse, type TemplateChildNode} from "@vue/compiler-dom";
import {expect, it} from "vitest";

function usesHtmlDirective(node: TemplateChildNode): boolean {
  if (node.type !== NodeTypes.ELEMENT) {
    return false;
  }

  return (
    node.props.some((prop) => prop.type === NodeTypes.DIRECTIVE && prop.name === "html") ||
    node.children.some(usesHtmlDirective)
  );
}

it("limits v-html to sanitized feed content and operator-provided CRM pages", () => {
  const sourceRoot = path.join(process.cwd(), "src");
  const components = fs
    .readdirSync(sourceRoot, {recursive: true, encoding: "utf8"})
    .filter((file) => file.endsWith(".vue"))
    .filter((file) => {
      const source = fs.readFileSync(path.join(sourceRoot, file), "utf8");
      return parse(source, {parseMode: "sfc"}).children.some(usesHtmlDirective);
    })
    .map((file) => file.split(path.sep).join("/"))
    .sort();

  expect(components).toEqual(["components/SanitizedHtml.vue", "views/CRMView.vue"]);
});
