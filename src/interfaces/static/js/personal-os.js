// Session-only local-human work; backend owns source, version and request identity.
export function createPersonalOsWorkspace({ apiRequest, approvalPort, documentRef = document, now = Date.now } = {}) {
  const root = documentRef.getElementById("personalOsWorkspace");
  let work = null;
  let lastWorkId = null;
  let expiresAt = 0;
  let busy = false;
  let generation = 0;
  async function request(...args) {
    const current = generation;
    const result = await apiRequest(...args);
    if (current !== generation) throw new Error("Phiên kết nối đã thay đổi.");
    return result;
  }
  let sources = [];
  let mounted = false;
  const field = (name) => root.querySelector(`[name="${name}"]`);
  const status = () => root.querySelector('[role="status"]');
  const say = (text) => { status().textContent = text; };
  function mount() {
    if (mounted) return;
    mounted = true;
    root.innerHTML = `
      <h2>Personal OS · công việc trên máy</h2>
      <p>LOCAL_ONLY · Bạn thực hiện công việc và nhập kết quả. Luồng này không gọi ChatGPT hoặc model.</p>
      <button class="button button-secondary" type="button" data-load-sources>Đọc danh sách nguồn được phép</button>
      <form class="workflow-form" data-begin>
        <label>Nguồn<select name="target_note" required><option value="">Đọc danh sách nguồn trước</option></select></label>
        <label>Mục tiêu<textarea name="outcome" maxlength="2000" required></textarea></label>
        <label>Tiêu chí nghiệm thu<textarea name="acceptance" maxlength="2000" required></textarea></label>
        <label>Chỉ đạo mới nhất<textarea name="latest" maxlength="2000" required></textarea></label>
        <button class="button" type="submit">Đọc nguồn và bắt đầu</button>
      </form>
      <section data-context hidden><h3>Nguồn đã đọc</h3><p data-context-summary></p><p data-expiry></p><button class="button button-secondary" type="button" data-revise>Đọc lại nguồn / sửa mục tiêu</button><details><summary>Nội dung nguồn · LOCAL_ONLY</summary><pre class="approval-diff" data-source-content></pre></details></section>
      <form class="workflow-form" data-result hidden>
        <h3>Kết quả công việc · chưa kiểm chứng</h3>
        <label>Mức độ hoàn thành<select name="result_outcome"><option value="DELIVERED">Đã giao kết quả</option><option value="PARTIAL">Một phần</option><option value="BLOCKED">Đang vướng</option></select></label>
        <label>Kết quả<textarea name="deliverable" maxlength="4000" required></textarea></label>
        <label>Bằng chứng<textarea name="evidence" maxlength="4000" required></textarea></label>
        <label>Đánh giá theo tiêu chí nghiệm thu<textarea name="result_acceptance" maxlength="4000" required></textarea></label>
        <label>Giả định<textarea name="assumptions" maxlength="4000"></textarea></label>
        <label>Nội dung thay thế toàn section<textarea name="replacement" maxlength="32000" rows="8"></textarea></label>
        <label>Bước tiếp theo<textarea name="next_action" maxlength="2000"></textarea></label>
        <button class="button" type="submit">Xem diff trước khi duyệt</button>
      </form>
      <button class="button button-secondary" type="button" data-view-draft hidden>Xem lại bản nháp đã gửi</button>
      <button class="button button-secondary" type="button" data-check-status>Kiểm tra trạng thái yêu cầu</button>
      <p role="status" aria-live="polite"></p>`;
    root.querySelector('[data-load-sources]').addEventListener('click', loadSources);
    root.querySelector('[data-revise]').addEventListener('click', () => {
      work = null;
      root.querySelector('[data-begin]').hidden = false;
      root.querySelector('[data-result]').hidden = true;
      say('Bản nháp được giữ. Đọc nguồn để tạo diff mới; đề xuất đã gửi vẫn cần kiểm tra trạng thái.');
      field('outcome').focus();
    });
    root.querySelector('[data-view-draft]').addEventListener('click', () => { root.querySelector('[data-result]').hidden = false; });
    root.querySelector('[data-check-status]').addEventListener('click', () => run(async () => {
      if (!lastWorkId) return say('Chưa có yêu cầu trong tab này.');
      const result = await request(`/personal-os/local/work/${encodeURIComponent(lastWorkId)}`, { omitSession: true });
      const labels = {
        draft: 'Đang soạn · chưa gửi đề xuất', prepared: 'Chờ duyệt · xem toàn bộ diff trong Cần quyết định',
        applied: 'Đã áp dụng · đã xác minh đọc lại',
        rejected: 'Đã từ chối hoặc hết hạn · yêu cầu đã kết thúc; đọc lại nguồn trước khi bắt đầu phiên mới',
        expired: 'Phiên không còn hoặc hết hạn · giữ bản nháp, đọc lại nguồn và bắt đầu phiên mới',
        failed: 'Yêu cầu thất bại · kiểm tra nguồn và nhật ký trước khi dựng diff mới',
        claimed: 'Kết quả chưa xác định · kiểm tra receipt, nhật ký và note; không gửi lại',
        needs_review: 'Cần kiểm tra receipt, nhật ký và note · không gửi lại',
      };
      say(labels[result.state] || 'Kết quả chưa xác định · kiểm tra receipt và nhật ký; không gửi lại');
      if (result.state === 'prepared') await approvalPort.loadPendingApprovals();
    }));
    root.querySelector('[data-begin]').addEventListener('submit', begin);
    root.querySelector('[data-result]').addEventListener('submit', finish);
  }
  async function run(operation) {
    if (busy) return;
    const current = generation;
    busy = true;
    root.querySelectorAll('button').forEach(b => { b.disabled = true; });
    try { await operation(); }
    catch (error) { if (current === generation && mounted) say(error.message || "Cần kiểm tra kết nối. Bản nháp vẫn ở trong tab."); }
    finally { if (current === generation) { busy = false; root.querySelectorAll('button').forEach(b => { b.disabled = false; }); } }
  }
  async function loadSources() {
    await run(async () => {
      sources = await request('/personal-os/local/sources', { omitSession: true });
      field('target_note').replaceChildren();
      for (const source of sources) {
        const option = documentRef.createElement('option');
        option.value = source.target_note;
        option.textContent = `${source.target_note} — ${source.section} · LOCAL_ONLY`;
        field('target_note').append(option);
      }
      say(sources.length ? "Chọn nguồn và nhập mục tiêu." : "Chưa có nguồn được phép.");
    });
  }
  async function begin(event) {
    event.preventDefault();
    await run(async () => {
      const source = sources.find(s => s.target_note === field('target_note').value);
      if (!source) return say("Chọn nguồn trong danh sách được phép.");
      // Explicit reread always invalidates the prior UI binding, preserving draft text.
      work = null;
      root.querySelector('[data-result]').hidden = true;
      const data = await request('/personal-os/local/work', { method: 'POST', omitSession: true, body: JSON.stringify({
        target_note: source.target_note, destination: 'local_human', fields: {
          outcome: field('outcome').value, use: 'Người dùng thực hiện trên máy', scope: source.section,
          acceptance: [field('acceptance').value], latest_boss_input: field('latest').value,
          confirmed_baseline: 'Nguồn vừa đọc', expected_output: 'Đề xuất T11', assumptions: '', decision_points: 'Duyệt diff riêng',
        },
      }) });
      work = data;
      lastWorkId = data.work_id;
      expiresAt = now() + data.expires_in_seconds * 1000;
      root.querySelector('[data-begin]').hidden = true;
      root.querySelector('[data-context]').hidden = false;
      root.querySelector('[data-context-summary]').textContent = `Nguồn: ${source.target_note}. Mục tiêu: ${data.context.outcome}. Tiêu chí: ${(data.context.acceptance || []).join('; ')}`;
      root.querySelector('[data-source-content]').textContent = data.context.source_content;
      root.querySelector('[data-expiry]').textContent = `Thay toàn bộ section: ${source.section} (không nối thêm). Phiên hết hạn lúc ${new Date(expiresAt).toLocaleTimeString('vi-VN')}. Đọc lại nguồn sẽ cần diff và duyệt mới.`;
      root.querySelector('[data-result]').hidden = false;
      say('Đã đọc nguồn. Nhập kết quả bên dưới; note chưa thay đổi.');
      field('deliverable').focus();
    });
  }
  async function finish(event) {
    event.preventDefault();
    if (!work || now() >= expiresAt) return say('Phiên hết hạn hoặc đã gửi. Giữ bản nháp và kiểm tra trạng thái trước khi đọc lại nguồn.');
    await run(async () => {
      const current = work;
      const submittedGeneration = generation;
      // Consume the UI submit binding before transport; a timeout never repeats the POST.
      work = null;
      const advisory = {
        deliverable: field('deliverable').value, evidence: [field('evidence').value],
        acceptance: [field('result_acceptance').value], assumptions: field('assumptions').value,
        latest_boss_input_applied: current.context.latest_boss_input,
        outcome: field('result_outcome').value, replacement: field('replacement').value,
        next_action: field('next_action').value,
      };
      let staged;
      try {
        staged = await request(`/personal-os/local/work/${encodeURIComponent(current.work_id)}/result`, { method: 'POST', omitSession: true, body: JSON.stringify({ advisory }) });
      } catch (error) {
        if (submittedGeneration !== generation) throw error;
        if (error.status === 422) {
          // Some validation errors arrive after the server consumes the work ID.
          let result;
          try {
            result = await request(`/personal-os/local/work/${encodeURIComponent(current.work_id)}`, { omitSession: true });
          } catch {
            throw new Error('Chưa xác nhận được phiên sau lỗi kiểm tra. Giữ bản nháp và kiểm tra trạng thái. Nếu yêu cầu vẫn đang soạn, hãy đọc lại nguồn để tạo phiên mới.');
          }
          if (submittedGeneration !== generation) throw error;
          if (result?.state === 'draft') {
            work = current;
          } else if (result?.state === 'expired') {
            throw new Error(`${error.message} Phiên đã kết thúc. Sửa bản nháp và chọn Đọc lại nguồn / sửa mục tiêu trước khi gửi.`);
          } else {
            throw new Error('Phiên không còn ở trạng thái soạn. Giữ bản nháp và kiểm tra trạng thái yêu cầu; không gửi lại.');
          }
        }
        if (!error.status || error.status >= 500) {
          throw new Error('Kết quả gửi chưa xác định. Giữ bản nháp, kiểm tra trạng thái yêu cầu và nhật ký; không gửi lại.');
        }
        throw error;
      }
      root.querySelector('[data-result]').hidden = true;
      root.querySelector('[data-view-draft]').hidden = false;
      approvalPort.captureSource('today', root.querySelector('[data-view-draft]'));
      approvalPort.trackStatus(staged.action_id, status());
      say('Chờ duyệt. Xem exact diff trong Cần quyết định; note chưa thay đổi.');
      await approvalPort.loadPendingApprovals();
    });
  }
  return Object.freeze({
    refresh(capabilities) {
      const enabled = capabilities?.runtimeCapabilities?.personalOsLocal === true;
      root.hidden = !enabled;
      if (enabled) mount();
    },
    clear() { generation += 1; busy = false; work = null; lastWorkId = null; sources = []; root.replaceChildren(); mounted = false; },
  });
}
