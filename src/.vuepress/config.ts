import { viteBundler } from '@vuepress/bundler-vite'
import { defineUserConfig } from "vuepress";
// import { hopeTheme } from "vuepress-theme-hope";
import markdownItAttrs from 'markdown-it-attrs';

import theme from "./theme.js";

export default defineUserConfig({
  base: "/",

  // Numbered presentation Markdown files are Marp sources. Their generated
  // HTML is copied into the public directory and must not be rebuilt as
  // ordinary VuePress pages at the same output path.
  pagePatterns: [
    "**/*.md",
    "!presentation/[0-9][0-9]-*.md",
    "!presentation/legacy-*.md",
    "!.vuepress",
    "!node_modules",
  ],

  head: [
    ["link", { rel: "icon", href: "/favicon.ico" }],
  ],

  lang: "zh-CN",
  title: "昇腾310B实战",
  description: "基于昇腾310B的边缘计算与人工智能推理部署开源教材",

  bundler: viteBundler({
    viteOptions: {
      server: {
        watch: {
          // Atomic writers (and another agent editing case9) create locked
          // .tmpdir/.tmp files under src/experiment. Watching them makes Vite
          // die with EBUSY; generated dist files are also not source.
          ignored: [
            "**/.*.tmpdir/**",
            "**/*.tmp",
            "**/.vuepress/dist/**",
          ],
        },
      },
    },
    vuePluginOptions: {},
  }),

  theme,

  // 和 PWA 一起启用
  // shouldPrefetch: false,
  plugins: [
    //markdownImagePlugin({
      // size: true,
      // obsidianSize: true,
    // }),
  ],
  extendsMarkdown: (md) => {
    md.use(markdownItAttrs);
    md.core.ruler.push("numbered_figures", (state) => {
      if (state.env.frontmatter?.figureNumbers !== true) return;

      let number = 0;
      for (let index = 1; index < state.tokens.length - 1; index++) {
        const inline = state.tokens[index];
        if (inline.type !== "inline" || inline.children?.[0]?.type !== "image") continue;

        const children = inline.children;
        const caption = children.findIndex((token) => token.type === "figcaption_open");
        const open = state.tokens[index - 1];
        const close = state.tokens[index + 1];
        if (open.type === "paragraph_open" && close.type === "paragraph_close" && children.length === 1) {
          // The theme's figure rule can run before image attributes are resolved.
          open.type = "figure_open";
          open.tag = "figure";
          close.type = "figure_close";
          close.tag = "figure";
          const title = new state.Token("text", "", 0);
          title.content = children[0].content;
          children.push(
            new state.Token("figcaption_open", "figcaption", 1),
            title,
            new state.Token("figcaption_close", "figcaption", -1),
          );
        } else if (open.type !== "figure_open" || caption < 0) {
          continue;
        }

        const prefix = new state.Token("text", "", 0);
        prefix.content = `图 ${++number}　`;
        children.splice(caption < 0 ? 2 : caption + 1, 0, prefix);
      }
    });
  },
});

