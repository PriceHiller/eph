import { Plugin } from "@opencode/plugin/tui";
import { Index } from "solid-js";

export default Plugin.define({
  id: "opencode-eph",
  setup(context) {
    return context.ui.slot({
      append: "session.composer.top",
      render: (props) => {
        const lines = () => {
          const message = context.data.session.message
            .list(props.sessionID)
            .findLast((item) => item.type === "assistant");
          if (!message) return [];
          return message.content.flatMap((part) => {
            if (
              part.type !== "tool" ||
              part.name !== "eph" ||
              part.state.status !== "running"
            )
              return [];
            const { status, output } = part.state.metadata;
            if (typeof status !== "string") return [];
            const { id } = part.state.input;
            const label = typeof id === "string" ? `eph [${id}]` : "eph";
            return [[label, status, output].filter(Boolean).join(" · ")];
          });
        };

        return (
          <Index each={lines()}>
            {(line) => (
              <text fg={context.theme.text.muted} wrapMode="none" truncate>
                {line()}
              </text>
            )}
          </Index>
        );
      },
    });
  },
});
