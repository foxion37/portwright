import patterns from '../../install/secret-patterns.json' with { type: 'json' };

const rules = patterns.patterns.map(({ regex, flags }) => new RegExp(regex, flags ?? ''));
const normalization = 'normalization' in patterns ? patterns.normalization : ['raw', 'percent-decode-once'];
if (!Array.isArray(normalization) || normalization.length !== 2 || !normalization.includes('raw') || !normalization.includes('percent-decode-once')) throw new Error('Invalid secret normalization policy');
const percentDecoder = new TextDecoder();

/** Shared free-text screen: the secret patterns on the raw text and on its once percent-decoded form. */
export function hasSecret(text: string): boolean {
  if (rules.some(rule => rule.test(text))) return true;
  if (!text.includes('%')) return false;
  const decoded = text.replace(/(?:%[0-9a-fA-F]{2})+/g, sequence => {
    try { return decodeURIComponent(sequence); }
    catch {
      const bytes = new Uint8Array(sequence.length / 3);
      for (let i = 0; i < bytes.length; i++) bytes[i] = parseInt(sequence.slice(i * 3 + 1, i * 3 + 3), 16);
      return percentDecoder.decode(bytes);
    }
  });
  return rules.some(rule => rule.test(decoded));
}
