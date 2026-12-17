// frontmatter의 title/summary 값에 콜론(:)이 있으면 YAML 파싱이 깨지므로 저장 전에 따옴표로 감싼다
function quoteFrontmatterColons(content) {
  if (!content.startsWith('---')) return content;
  const end = content.indexOf('---', 3);
  if (end === -1) return content;
  const front = content.slice(0, end);
  const fixed = front.replace(/^(title|summary):[ \t]*([^"'\n][^\n]*)$/gm, (line, key, val) => {
    if (!val.includes(':')) return line;
    return `${key}: "${val.trim().replace(/"/g, '\\"')}"`;
  });
  return fixed + content.slice(end);
}


// AI 응답이 중간에 끊기면 머리말(frontmatter)이 닫히지 않은 채 저장돼 사이트 빌드 전체가 멈춘다
// (2026-12-16 부동산 트렌드 글: 197바이트, summary 따옴표가 닫히지 않음 → 배포 3회 연속 실패).
// 저장 직전에 머리말이 제대로 닫혔는지, 따옴표 짝이 맞는지, 본문이 충분한지 확인한다.
function isCompletePost(content, minBody = 200) {
  if (typeof content !== 'string') return false;
  const text = content.trimStart();
  if (!text.startsWith('---')) return false;
  const close = text.indexOf('\n---', 3);
  if (close === -1) return false;
  const front = text.slice(3, close);
  for (const line of front.split('\n')) {
    const quotes = (line.match(/(?<!\\)"/g) || []).length;
    if (quotes % 2 !== 0) return false;
  }
  if (!/^title:\s*\S/m.test(front)) return false;
  const body = text.slice(close + 4).trim();
  return body.length >= minBody;
}

// 완전한 글만 저장한다. 저장했으면 true, 건너뛰었으면 false.
function savePostIfComplete(fs, filePath, content) {
  if (!isCompletePost(content)) {
    console.log(`글이 중간에 끊겼거나 형식이 깨져 저장하지 않음: ${filePath}`);
    return false;
  }
  fs.writeFileSync(filePath, content, 'utf8');
  return true;
}

module.exports = { quoteFrontmatterColons, isCompletePost, savePostIfComplete };
