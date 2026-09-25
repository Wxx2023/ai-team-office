/* Optional cloud routing advice on the existing internal delegation form. */
'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const pct = n => (n * 100).toFixed(0) + '%';
  let pending = false;
  const snapshot = form => form.elements.instruction.value;
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-jev]');
    if (!button || pending) return;
    const action = button.dataset.jev;
    const output = byId(action === 'recommend' ? 'jev-advice' : 'jev-status');
    if (!output) return;
    pending = true; button.disabled = true; output.textContent = '处理中…';
    try {
      if (action === 'save' || action === 'clear') {
        const input = byId('jev-api-key');
        const key = action === 'clear' ? '' : input.value.trim();
        if (action === 'save' && !key) throw new Error('请先输入 API Key；留空不会修改已保存密钥。');
        await api('/api/settings', {typesafe_api_key: key});
        input.value = '';
        output.textContent = action === 'clear' ? '已清除 Jev 密钥。' : '密钥已加密保存，可点击测试连接。';
      } else if (action === 'status') {
        const result = await api('/api/jev/status', {});
        output.textContent = `${result.configured ? '已配置密钥' : '尚未配置密钥'}；今日 ${result.today_calls}/${result.daily_limit} 次，成功 ${result.today_success} 次；已知输入 ${result.input_tokens} tokens、输出 ${result.output_tokens} tokens；${result.unknown_usage_calls} 次用量未知。费用请查看 TypeSafe 账单。`;
      } else {
        const form = byId('boss-delegate-form');
        const text = action === 'test' ? '请整理下周的短视频选题和内容排期。' : snapshot(form);
        const oldOwner = form.elements.owner.value;
        if (!text.trim()) throw new Error('请先填写交办内容。');
        if (action !== 'test' && !byId('jev-public-input').checked) throw new Error('请勾选确认本次交办内容可发送给 TypeSafe 云端。');
        const result = await api('/api/jev/recommend', {instruction: text, public_input_confirmed: true});
        if (!output.isConnected) return;
        if (action === 'test') {
          output.textContent = `连接成功：${result.model}；示例推荐 ${role(result.owner)?.name || '需澄清'}。`;
        } else {
          const changed = snapshot(form) !== text || form.elements.owner.value !== oldOwner || !byId('jev-public-input').checked;
          const available = [...form.elements.owner.options].some(option => option.value === result.owner);
          if (!changed && !result.review_required && available) form.elements.owner.value = result.owner;
          output.textContent = `Jev 建议：${result.owner ? role(result.owner).name : '先澄清需求'}；选项概率 ${pct(result.probability)}，置信度 ${pct(result.confidence)}，表达紧急需求的概率 ${pct(result.urgency)}。` + (changed ? '内容或负责人已变化，未应用此建议，请重新分析。' : result.review_required || !available ? '建议不够明确，已保留原负责人，请手动选择。' : '已填入负责方式，可修改后生成任务卡。') + ' 此结果仅为建议，不表示事实已核实。';
        }
      }
    } catch (error) {
      output.textContent = error.message + ' 可以继续手动选择负责人并交办。';
    } finally {
      pending = false; button.disabled = false;
    }
  });
})();
