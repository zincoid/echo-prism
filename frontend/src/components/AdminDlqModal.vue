<script setup lang="ts">
import { onBeforeUnmount, onMounted } from "vue";
import { RotateCcw, ShieldAlert, Trash2, X } from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();

function closeModal(): void {
  store.isDlqOpen = false;
}

function handleKeydown(e: KeyboardEvent): void {
  if (e.key === "Escape" && store.isDlqOpen) {
    closeModal();
  }
}

onMounted(() => window.addEventListener("keydown", handleKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="store.isDlqOpen"
      class="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 backdrop-blur-[2px] p-4"
      @click.self="closeModal"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="死信台账"
        class="w-full max-w-2xl rounded-2xl bg-white border border-slate-200/90 shadow-2xl overflow-hidden flex flex-col max-h-[80vh]"
      >
        <div
          class="px-6 py-4 border-b border-slate-100 flex items-center justify-between gap-3"
        >
          <div class="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <ShieldAlert class="w-4 h-4 text-amber-500" />
            <span>死信台账</span>
          </div>
          <div class="flex items-center gap-2 shrink-0">
            <button
              v-if="store.failedTasks.length > 0"
              type="button"
              :disabled="store.isBusy"
              class="h-8 px-2.5 rounded-lg border border-slate-200 bg-white hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-40 text-slate-600 text-xs font-medium inline-flex items-center gap-1.5 transition cursor-pointer"
              @click="store.clearDeadLetters()"
            >
              <Trash2 class="w-3.5 h-3.5" />
              <span>清空</span>
            </button>
            <button
              type="button"
              aria-label="关闭"
              class="h-8 w-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition cursor-pointer shrink-0"
              @click="closeModal"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
        </div>

        <div class="flex-1 overflow-y-auto p-5 space-y-3 bg-[#F8FAFC]/60">
          <div
            v-if="store.failedTasks.length === 0"
            class="rounded-xl border border-dashed border-slate-200 bg-white text-xs text-slate-400 text-center py-12"
          >
            当前无死信任务记录。
          </div>

          <div
            v-for="item in store.failedTasks"
            :key="item.id"
            class="rounded-xl border border-slate-200/80 bg-white p-4 flex items-start justify-between gap-4 shadow-[0_1px_2px_rgba(15,23,42,0.03)]"
          >
            <div class="space-y-1.5 min-w-0">
              <div class="flex flex-wrap items-center gap-2 text-xs">
                <span class="font-mono font-semibold text-slate-900">
                  #{{ item.id }} {{ item.task_type }}
                </span>
                <span class="text-slate-500 font-mono">
                  target={{ item.target_id }}
                </span>
                <span
                  class="px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 text-[11px] tabular-nums"
                >
                  重试 {{ item.attempts }} 次
                </span>
              </div>
              <p class="text-xs text-rose-700 leading-relaxed break-words">
                [{{ item.error_type }}] {{ item.error_message }}
              </p>
            </div>

            <button
              type="button"
              :disabled="item.status === 'replayed'"
              class="h-8 shrink-0 px-3 rounded-lg text-xs font-medium inline-flex items-center justify-center gap-1.5 transition cursor-pointer"
              :class="
                item.status === 'replayed'
                  ? 'bg-slate-100 text-slate-400 cursor-not-allowed'
                  : 'bg-indigo-600 hover:bg-indigo-500 text-white shadow-xs'
              "
              @click="store.replayDeadLetter(item.id)"
            >
              <RotateCcw class="w-3.5 h-3.5" />
              <span>{{ item.status === "replayed" ? "已重投" : "重置并重投" }}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
