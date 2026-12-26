<script setup lang="ts">
import { RotateCcw, ShieldAlert, X } from "lucide-vue-next";
import { useWorkbenchStore } from "../stores/workbench";

const store = useWorkbenchStore();
</script>

<template>
  <div
    v-if="store.isDlqOpen"
    class="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
  >
    <div
      class="w-full max-w-2xl rounded-2xl border border-slate-800 bg-slate-900 shadow-2xl overflow-hidden flex flex-col max-h-[80vh]"
    >
      <div class="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between">
        <div class="flex items-center gap-2 text-sm font-bold text-white">
          <ShieldAlert class="w-4 h-4 text-amber-400" />
          跨队列死信台账与一键重投 (Admin DLQ)
        </div>
        <button
          type="button"
          class="text-slate-400 hover:text-white cursor-pointer"
          @click="store.isDlqOpen = false"
        >
          <X class="w-4 h-4" />
        </button>
      </div>

      <div class="flex-1 overflow-y-auto p-4 space-y-2.5">
        <div
          v-if="store.failedTasks.length === 0"
          class="text-xs text-slate-400 text-center py-10"
        >
          当前无死信任务记录。
        </div>

        <div
          v-for="item in store.failedTasks"
          :key="item.id"
          class="rounded-xl border border-slate-800 bg-slate-950 p-3.5 flex items-start justify-between gap-3"
        >
          <div class="space-y-1 min-w-0">
            <div class="flex items-center gap-2 text-xs">
              <span class="font-mono font-semibold text-amber-300">
                #{{ item.id }} {{ item.task_type }}
              </span>
              <span class="text-slate-400 font-mono">
                target={{ item.target_id }}
              </span>
              <span class="text-slate-500">attempts={{ item.attempts }}</span>
            </div>
            <p class="text-xs text-rose-300 break-words">
              [{{ item.error_type }}] {{ item.error_message }}
            </p>
          </div>

          <button
            type="button"
            :disabled="item.status === 'replayed'"
            class="shrink-0 px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1 transition cursor-pointer"
            :class="
              item.status === 'replayed'
                ? 'bg-slate-800 text-slate-500 cursor-not-allowed'
                : 'bg-sky-500 hover:bg-sky-400 text-slate-950'
            "
            @click="store.replayDeadLetter(item.id)"
          >
            <RotateCcw class="w-3.5 h-3.5" />
            {{ item.status === "replayed" ? "已重投" : "重置状态并重投" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
