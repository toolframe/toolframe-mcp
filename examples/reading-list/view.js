import { App } from "@modelcontextprotocol/ext-apps";

const app = new App({ name: "Reading list", version: "0.1.0" });
const theme = (ctx) => {
  if (ctx?.theme) document.documentElement.dataset.theme = ctx.theme;
};
app.onhostcontextchanged = theme;
app.ontoolresult = ({ structuredContent, _meta }) => {
  const books = structuredContent.books;
  const main = document.querySelector("main");
  const status = document.querySelector("[role=status]");
  document.querySelector("small").textContent =
    books.length +
    " stories · " +
    books.reduce((n, b) => n + b.minutes, 0) +
    " min";
  main.replaceChildren();
  for (const [index, book] of books.entries()) {
    const row = document.createElement("button");
    row.type = "button";
    row.setAttribute("aria-pressed", "false");
    row.innerHTML =
      '<span class="cover"></span><span><b></b><span class="author"></span></span><span class="time"></span><span class="check" aria-hidden="true"></span>';
    const cover = _meta?.palette?.[index];
    if (["orchard", "europa", "fog"].includes(cover))
      row.querySelector(".cover").classList.add(cover);
    row.querySelector("b").textContent = book.title;
    row.querySelector(".author").textContent = book.author;
    row.querySelector(".time").textContent = book.minutes + " min";
    row.onclick = async () => {
      try {
        await app.updateModelContext({
          content: [
            {
              type: "text",
              text: "Selected story: " + book.title + " by " + book.author,
            },
          ],
        });
        for (const item of main.children)
          item.setAttribute("aria-pressed", String(row === item));
        status.textContent = "";
      } catch {
        status.textContent =
          "Selection unavailable. Mention the story title in your message.";
      }
    };
    main.append(row);
  }
};
app.connect().then(() => theme(app.getHostContext()));
