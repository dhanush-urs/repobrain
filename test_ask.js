const res = await fetch("http://localhost:8000/api/v1/repos/ec8707ac-dd48-45e4-ab34-e6bfe0f2088d/ask-v2", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ question: "what languages are used in the repo" })
});
console.log(res.status);
const text = await res.text();
console.log(text.substring(0, 100));
try {
  JSON.parse(text);
  console.log("JSON is valid!");
} catch(e) {
  console.log("JSON is invalid:", e.message);
}
