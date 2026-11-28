const frame = document.getElementById("messages");
const input = JSON.parse(document.getElementById("renderer-input").textContent);
const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
let scrolledToNewest = false;

addEventListener("message", (event) => {
	if (event.source !== frame.contentWindow) return;
	if (event.data?.type === "discord-message-renderer:ready") {
		frame.contentWindow.postMessage({
			type: "discord-message-renderer:render",
			input: { ...input, context: { ...input.context, timeZone } },
			options: { theme: "ash", imageBaseUrl: "/discord-images" },
		}, location.origin);
	}
	if (event.data?.type === "discord-message-renderer:height") {
		frame.style.height = `${event.data.height}px`;
		if (!scrolledToNewest && event.data.height > 0) {
			scrolledToNewest = true;
			scrollTo(0, document.body.scrollHeight);
		}
	}
});

frame.src = "/embed.html";
