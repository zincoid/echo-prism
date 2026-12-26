<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Loader2,
  MessageSquareText,
  Send,
  Sparkles,
  Square,
} from "lucide-vue-next";
import type {
  AnalysisTaskRecord,
  EvidenceItem,
  FollowupTurn,
} from "../types/domain";
import { useWorkbenchStore } from "../stores/workbench";
import { renderGroundedBlockMarkdown } from "../utils/markdown";

const props = defineProps<{
  task: AnalysisTaskRecord;
}>();

const store = useWorkbenchStore();
const question = ref("");

watch(
  () => props.task.id,
  () => {
    question.value = "";
  }
);

const activeStream = computed(() =>
  store.activeFollowup?.taskId === props.task.id ? store.activeFollowup : null
);

const isStreamingOtherTask = computed(
  () =>
    store.activeFollowup !== null &&
    store.activeFollowup.taskId !== props.task.id
);

function cleanTopicTitle(raw: string): string {
  const stripped = raw
    .replace(/^[一二三四五六七八九十\d]+[、.．:：\s]+/, "")
    .replace(/[（(][^）)]*[）)]/g, "")
    .split(/[：:]/)[0]
    .trim();
  return stripped.length > 18 ? `${stripped.slice(0, 18)}…` : stripped;
}

const suggestedQuestions = computed<string[]>(() => {
  const report = props.task.report;
  if (!report) return [];
  const asked = new Set(props.task.followups.map((t) => t.question.trim()));
  const candidates: string[] = [];

  const evList = Object.values(report.evidence_map ?? {});
  const overview = evList.find((ev) => ev.kind === "overview");
  const clusters = (overview?.rows ?? [])
    .map((r) => String(r.topic_label ?? "").trim())
    .filter((label) => label.length >= 2);

  if (clusters.length > 0) {
    candidates.push(`展开看看「${clusters[0]}」里的高赞代表性原话`);
  } else if (report.sections.length > 0) {
    const firstTitle = cleanTopicTitle(report.sections[0].heading);
    if (firstTitle) {
      candidates.push(`展开看看「${firstTitle}」有哪些高赞代表性原话`);
    }
  }

  if (clusters.length > 1) {
    candidates.push(`「${clusters[1]}」主要在聊什么？有哪些典型评论？`);
  } else if (report.sections.length > 1) {
    const secondTitle = cleanTopicTitle(report.sections[1].heading);
    if (secondTitle) {
      candidates.push(`进一步展开分析「${secondTitle}」的具体表现与原因`);
    }
  }

  const hasThreads = evList.some((ev) => ev.kind === "thread");
  if (!hasThreads) {
    candidates.push("挑几条热门高赞评论，展开看看底下的楼中楼回复");
  } else {
    candidates.push("评论区里观众最常问或争议最大的问题具体有哪些？");
  }

  return candidates.filter((q) => !asked.has(q)).slice(0, 3);
});

function newEvidenceEntries(turn: FollowupTurn): EvidenceItem[] {
  return Object.values(turn.new_evidence ?? {});
}

async function submitQuestionText(text: string): Promise<void> {
  const q = text.trim();
  if (q.length < 2 || store.activeFollowup !== null) return;
  const ok = await store.submitFollowup(q);
  if (ok && question.value.trim() === q) {
    question.value = "";
  }
}

async function handleAsk(): Promise<void> {
  await submitQuestionText(question.value);
}

async function handleQuickAsk(prompt: string): Promise<void> {
  question.value = prompt;
  await submitQuestionText(prompt);
}

function onAnswerClick(event: MouseEvent): void {
  const target = (event.target as HTMLElement | null)?.closest(
    "[data-evidence-id]"
  ) as HTMLElement | null;
  const eid = target?.getAttribute("data-evidence-id");
  if (eid) {
    store.focusEvidence(eid);
  }
}

const MARKDOWN_PROSE_CLASS =
  "rounded-xl bg-slate-50/90 border border-slate-200/60 px-4 py-3.5 text-sm text-slate-700 leading-7 space-y-2.5 " +
  "[&_ul]:list-disc [&_ul]:pl-5 [&_ul]:space-y-1 [&_ol]:list-decimal [&_ol]:pl-5 [&_ol]:space-y-1 " +
  "[&_strong]:font-semibold [&_strong]:text-slate-900 " +
  "[&_h1]:text-base [&_h1]:font-semibold [&_h1]:text-slate-900 " +
  "[&_h2]:text-[15px] [&_h2]:font-semibold [&_h2]:text-slate-900 " +
  "[&_h3]:text-sm [&_h3]:font-semibold [&_h3]:text-slate-900 " +
  "[&_h4]:text-sm [&_h4]:font-semibold [&_h4]:text-slate-900 " +
  "[&_blockquote]:border-l-2 [&_blockquote]:border-indigo-300 [&_blockquote]:pl-3 [&_blockquote]:text-slate-600 " +
  "[&_hr]:border-slate-200/80 " +
  "[&_code]:px-1 [&_code]:py-0.5 [&_code]:rounded [&_code]:bg-slate-200/70 [&_code]:text-xs [&_code]:font-mono " +
  "[&_pre]:p-3 [&_pre]:rounded-lg [&_pre]:bg-slate-900 [&_pre]:text-slate-100 [&_pre]:text-xs [&_pre]:overflow-x-auto [&_pre_code]:bg-transparent [&_pre_code]:p-0 " +
  "[&_table]:w-full [&_table]:text-left [&_table]:text-xs [&_table]:border-collapse " +
  "[&_thead]:bg-slate-50 [&_th]:px-3 [&_th]:py-2 [&_th]:font-semibold [&_th]:text-slate-700 [&_th]:border-b [&_th]:border-slate-200/80 " +
  "[&_td]:px-3 [&_td]:py-2 [&_td]:text-slate-600 [&_td]:border-b [&_td]:border-slate-100 [&_tr:last-child_td]:border-b-0";
</script>

<template>
  <section
    v-if="task.report"
    class="rounded-2xl bg-white border border-slate-200/80 p-6 shadow-[0_1px_2px_rgba(15,23,42,0.03)] space-y-5"
    @click="onAnswerClick"
  >
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-2">
        <MessageSquareText class="w-4 h-4 text-indigo-600" />
        <h3 class="text-sm font-semibold text-slate-900">交互问答</h3>
      </div>
      <span class="text-xs text-slate-400">
        可深挖评论原话与数据细节
      </span>
    </div>

    <div
      v-if="task.followups.length > 0 || activeStream"
      class="space-y-4"
    >
      <div
        v-for="(turn, idx) in task.followups"
        :key="idx"
        class="space-y-4"
      >
        <div class="flex justify-end">
          <div
            class="max-w-[85%] rounded-xl bg-indigo-50/90 border border-indigo-200/70 px-4 py-2.5 text-sm font-medium text-slate-900 leading-relaxed whitespace-pre-wrap break-words"
          >
            {{ turn.question }}
          </div>
        </div>

        <div class="space-y-2">
          <div
            :class="MARKDOWN_PROSE_CLASS"
            v-html="renderGroundedBlockMarkdown(turn.answer)"
          ></div>

          <div
            v-if="newEvidenceEntries(turn).length > 0"
            class="flex flex-wrap items-center gap-1.5"
          >
            <span class="text-[11px] text-slate-400">本次新增溯源</span>
            <button
              v-for="ev in newEvidenceEntries(turn)"
              :key="ev.evidence_id"
              type="button"
              :title="ev.title"
              class="h-6 px-2 rounded-md text-[11px] font-mono font-medium bg-indigo-50/80 text-indigo-700 border border-indigo-200/70 hover:bg-indigo-100 transition inline-flex items-center gap-1 cursor-pointer"
              @click.stop="store.focusEvidence(ev.evidence_id)"
            >
              <span>{{ ev.evidence_id }}</span>
              <span class="font-sans text-indigo-600/80 max-w-[140px] truncate">
                {{ ev.title }}
              </span>
            </button>
          </div>
        </div>
      </div>

      <!-- Live Streaming Follow-up Turn -->
      <div v-if="activeStream" class="space-y-4">
        <div class="flex justify-end">
          <div
            class="max-w-[85%] rounded-xl bg-indigo-50/90 border border-indigo-200/70 px-4 py-2.5 text-sm font-medium text-slate-900 leading-relaxed whitespace-pre-wrap break-words"
          >
            {{ activeStream.question }}
          </div>
        </div>
        <div :class="MARKDOWN_PROSE_CLASS">
          <div
            class="inline-flex items-center gap-2 text-xs font-medium text-indigo-600"
          >
            <Loader2 class="w-3.5 h-3.5 animate-spin shrink-0" />
            <span>{{ activeStream.statusMessage }}</span>
          </div>
          <div
            v-if="activeStream.answerText"
            class="pt-1"
            v-html="renderGroundedBlockMarkdown(activeStream.answerText)"
          ></div>
        </div>
      </div>
    </div>

    <!-- Contextual Quick Follow-up Suggestions -->
    <div
      v-if="suggestedQuestions.length > 0 && !activeStream"
      class="flex flex-wrap items-center gap-2"
    >
      <span
        class="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400"
      >
        <Sparkles class="w-3 h-3 text-indigo-400" />
        <span>快捷追问</span>
      </span>
      <button
        v-for="q in suggestedQuestions"
        :key="q"
        type="button"
        :disabled="isStreamingOtherTask"
        class="px-2.5 py-1 rounded-full text-xs text-slate-600 bg-slate-50 hover:bg-indigo-50 hover:text-indigo-700 border border-slate-200/80 hover:border-indigo-200 disabled:opacity-50 transition cursor-pointer"
        @click="handleQuickAsk(q)"
      >
        {{ q }}
      </button>
    </div>

    <form
      class="flex items-center gap-2 rounded-2xl bg-slate-50 border border-slate-200/90 focus-within:bg-white focus-within:border-indigo-400 focus-within:ring-4 focus-within:ring-indigo-500/10 transition p-1.5"
      @submit.prevent="handleAsk"
    >
      <input
        v-model="question"
        type="text"
        :disabled="activeStream !== null || isStreamingOtherTask"
        placeholder="针对报告细节继续追问，例如：某类高赞评论具体在聊什么？"
        class="h-9 flex-1 bg-transparent px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:opacity-60 disabled:cursor-not-allowed"
      />
      <button
        v-if="activeStream"
        type="button"
        class="h-9 shrink-0 px-4 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-medium inline-flex items-center justify-center gap-1.5 transition cursor-pointer"
        @click="store.cancelFollowup()"
      >
        <Square class="w-3 h-3 fill-current" />
        <span>停止</span>
      </button>
      <button
        v-else
        type="submit"
        :disabled="isStreamingOtherTask || question.trim().length < 2"
        :title="isStreamingOtherTask ? '另一条记录的追问正在生成中' : '发送追问'"
        class="h-9 shrink-0 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 shadow-xs transition cursor-pointer"
      >
        <Send class="w-3.5 h-3.5" />
        <span>发送</span>
      </button>
    </form>
  </section>
</template>
