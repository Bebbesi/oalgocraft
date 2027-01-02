package ca.spottedleaf.starlight.common.thread;

import ca.spottedleaf.starlight.common.util.IntegerUtil;
import ca.spottedleaf.starlight.interndep.flowsched.executor.LockToken;

public record LockTokenImpl(int ownerTag, long pos) implements LockToken {

    @Override
    public int hashCode() {
        final long h = IntegerUtil.hash2(this.pos);
        return IntegerUtil.hash1(((int) h) ^ ((int) (h >>> 32)) ^ (this.ownerTag * 0x9E3779B9));
    }
}
