const content = "The project is a modern, feature-rich TODO list application built with a FastAPI backend and vanilla JavaScript frontend, using a MySQL database. It includes core functionality like CRUD tasks, task priorities, and due date tracking, as well as advanced features such as search, filtering, sorting, task insights, inline editing, dark mode, toast notifications, local caching, and keyboard shortcuts.";
const rendered = content
        .replace(/`([^`]+)`/g, '<code class="px-1 py-0.5 rounded bg-black/20 font-mono text-[11px]">$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, '<em class="opacity-80">$1</em>');
console.log("RENDERED:", rendered);
