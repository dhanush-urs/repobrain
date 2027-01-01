const http = require("http");
const req = http.request(
  {
    hostname: "localhost",
    port: 3000,
    path: "/api/v1/repos/ad999456-7c37-4688-a00d-3cf79d4d8d63/ask",
    method: "POST",
    headers: { "Content-Type": "application/json" },
  },
  (res) => {
    let body = "";
    res.on("data", (d) => (body += d));
    res.on("end", () => console.log("BODY:", body.substring(0, 500)));
  }
);
req.write(JSON.stringify({ question: "What does this project do?", top_k: 3 }));
req.end();
