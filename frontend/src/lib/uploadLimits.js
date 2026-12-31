// Pictures and videos: the standard sizes, checked here so a wrong file is refused before it is uploaded. The server
// checks the same again, and the file's content (releases/services/image_store.py, file_check.py).
export const PICTURE_TYPES = ['png', 'jpg', 'jpeg', 'gif', 'webp'];
export const VIDEO_TYPES = ['mp4', 'webm'];
export const MAX_PICTURE_MB = 10;
export const MAX_VIDEO_MB = 25;
export const MEDIA_ACCEPT = [...PICTURE_TYPES, ...VIDEO_TYPES].map((type) => `.${type}`).join(',');
export const MEDIA_HINT = `Pictures (PNG, JPG, GIF, WebP) up to ${MAX_PICTURE_MB} MB, videos (MP4, WebM) up to ${MAX_VIDEO_MB} MB.`;

export const formatSize = (bytes) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

const extension = (file) => file.name.split('.').pop().toLowerCase();
export const isMedia = (file) => [...PICTURE_TYPES, ...VIDEO_TYPES].includes(extension(file));

// Why this picture or video can't be uploaded; null when it can.
export function mediaProblem(file) {
  if (!isMedia(file)) return `${file.name}: not a picture or video that can be used. ${MEDIA_HINT}`;
  const video = VIDEO_TYPES.includes(extension(file));
  const most = video ? MAX_VIDEO_MB : MAX_PICTURE_MB;
  if (file.size > most * 1024 * 1024) {
    return `${file.name} is ${formatSize(file.size)}: ${video ? 'videos' : 'pictures'} can be up to ${most} MB.`;
  }
  return file.size === 0 ? `${file.name} is empty.` : null;
}
