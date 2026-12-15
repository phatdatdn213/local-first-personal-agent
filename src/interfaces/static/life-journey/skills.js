const skill = (id, name, description, canUse = () => true) => ({ id, name, description, canUse });
const passive = (id, name, description) => ({ id, name, description, passive: true });
const plan = (battle) => battle.intent === 'heavy';
const healthLow = (battle) => battle.hp * 2 <= battle.maxHp;

export const classes = [
  { id: 'warden', title: 'Hộ vệ', icon: '🛡️', stats: ['vit', 'str'], description: 'Chịu đòn và phản kích.', skills: [
    skill('shield', 'Dựng khiên', 'Tạo lá chắn theo VIT.'),
    skill('rebound', 'Phản chấn', 'Đỡ đòn nặng rồi phản công theo STR.', plan),
    passive('stand', 'Bất khuất', 'Trụ lại ở 1 HP sau đòn chí tử đầu tiên.'),
    skill('fortress', 'Thành lũy', 'Chặn toàn bộ sát thương trong lượt này.'),
  ] },
  { id: 'blade', title: 'Kiếm vũ', icon: '⚔️', stats: ['str', 'dex'], description: 'Đánh nhanh và tận dụng sơ hở.', skills: [
    skill('twin', 'Song kích', 'Hai nhát đánh, nhát đầu theo STR và nhát sau theo DEX.'),
    skill('sidestep', 'Lách bước', 'Né một đòn thường rồi phản công.', (b) => b.intent === 'normal'),
    skill('exploit', 'Phá thế', 'Đánh sau khi né và làm yếu đòn của boss.', (b) => b.lastDodged),
    skill('blade-dance', 'Vũ điệu lưỡi kiếm', 'Né đòn, phản công và kết liễu trong cùng lượt.'),
  ] },
  { id: 'tactician', title: 'Chiến thuật gia', icon: '🧭', stats: ['int', 'dex'], description: 'Đọc nhịp và đánh đúng lúc.', skills: [
    skill('analyze', 'Phân tích', 'Xem trước hai hành động của boss.'),
    skill('mark', 'Đánh dấu sơ hở', 'Phản công theo DEX vào đúng lượt boss ra đòn nặng.', plan),
    skill('delay', 'Bẻ nhịp', 'Trì hoãn đòn nặng sang lượt tiếp theo.', plan),
    skill('checkmate', 'Nước cờ quyết định', 'Sau hai lần phản công đòn nặng, chặn và phản công đòn nặng kế tiếp.', (b) => b.openings >= 2 && plan(b)),
  ] },
  { id: 'sage', title: 'Hiền giả', icon: '🔮', stats: ['int', 'spi'], description: 'Đọc cơ chế và chuẩn bị phòng thủ.', skills: [
    skill('seal', 'Ấn hộ mệnh', 'Lá chắn theo SPI. INT gia cố khi boss sắp tung đòn nặng.'),
    skill('cleanse', 'Giải ấn', 'Xóa suy yếu và bảo vệ khỏi hiệu ứng trong lượt này.', (b) => b.weak || b.intent === 'hex'),
    passive('talisman', 'Hộ phù', 'Hồi HP khi lá chắn bị phá.'),
    skill('barrier', 'Kết giới', 'Chặn sát thương và hiệu ứng trong hai lượt liên tiếp.'),
  ] },
  { id: 'healer', title: 'Y sư', icon: '🌿', stats: ['spi', 'vit'], description: 'Hồi phục để trụ trận dài.', skills: [
    skill('mend', 'Dưỡng thương', 'Hồi một phần HP tối đa, SPI tăng lượng hồi.'),
    skill('overflow', 'Hồi sức', 'Hồi HP và biến phần hồi dư thành lá chắn.'),
    passive('pulse', 'Giữ mạch', 'Đỡ thành công đòn nặng để hồi HP đầu lượt sau.'),
    passive('revive', 'Hồi sinh', 'Một lần mỗi trận, đứng dậy với nửa HP sau khi bị hạ.'),
  ] },
  { id: 'bard', title: 'Nhạc sư', icon: '♫', stats: ['cha', 'spi'], description: 'Giữ nhịp giữa tấn công và phòng thủ.', skills: [
    skill('soothe', 'Khúc an tâm', 'Hồi HP theo SPI và tích Nhịp theo CHA.'),
    passive('harmony', 'Hòa âm', 'Luân phiên Đánh và Đỡ đòn để tích thêm Nhịp.'),
    skill('chorus', 'Điệp khúc', 'Tiêu 1 Nhịp để hồi HP và làm yếu đòn sắp tới.', (b) => b.rhythm >= 1),
    skill('dawn', 'Khúc bình minh', 'Tiêu toàn bộ Nhịp để hồi HP và dựng lá chắn.', (b) => b.rhythm >= 1),
  ] },
  { id: 'envoy', title: 'Sứ giả', icon: '📜', stats: ['cha', 'int'], description: 'Dụ đối thủ lộ sơ hở.', skills: [
    skill('bait', 'Khiêu khích', 'Dùng CHA để dụ các đòn thường sắp tới.'),
    skill('read', 'Đọc vị', 'Khai thác đòn bị dụ, đánh theo INT và làm yếu đòn boss.', (b) => b.intent === 'normal' && b.bait > 0),
    skill('feint', 'Nghi binh', 'Đỡ đòn bị dụ để boss hụt đà.', (b) => b.intent === 'normal' && b.bait > 0),
    skill('outplay', 'Đảo thế', 'Sau hai lần khai thác đòn bị dụ, buộc boss bỏ một lượt.', (b) => b.openings >= 2),
  ] },
  { id: 'wanderer', title: 'Viễn hành', icon: '🥾', stats: ['dex', 'vit'], description: 'Luân phiên né đòn và lấy lại sức.', skills: [
    skill('lightstep', 'Bước nhẹ', 'Né một đòn thường, có thể phản công theo DEX.', (b) => b.intent === 'normal'),
    skill('breath', 'Lấy lại hơi', 'Đỡ đòn sau khi đã né để hồi HP theo VIT.', (b) => b.sawDodge),
    skill('momentum', 'Chạy đà', 'Sau khi đã né và đỡ ở hai lượt, tung đòn mạnh.', (b) => b.sawDodge && b.sawGuard),
    skill('long-road', 'Đường dài', 'Khi còn nửa HP trở xuống, hồi HP và né trong hai lượt.', healthLow),
  ] },
];
