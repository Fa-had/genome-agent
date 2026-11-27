// Placeholder so the 4th container is healthy before the Next.js app exists (T-09).
const http = require("http");
http
  .createServer((req, res) => {
    res.writeHead(200, { "Content-Type": "text/html" });
    res.end("<h1>Genome Agent frontend placeholder</h1><p>Research use only.</p>");
  })
  .listen(3000, () => console.log("frontend placeholder on :3000"));
