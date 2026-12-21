#pragma once

#include <memory>

#include "effects/effectchain.h"

class ControlPushButton;

/// OutputEffectChain is hardwired to only one of Mixxx's outputs.
/// This is used for the main mix equalizer.
class OutputEffectChain : public EffectChain {
    Q_OBJECT
  public:
    OutputEffectChain(EffectsManager* pEffectsManager,
            EffectsMessengerPointer pEffectsMessenger);
    ~OutputEffectChain() override;

  private:
    static QString formatEffectChainGroup(const QString& group);
    std::unique_ptr<ControlPushButton> m_pControlReset;
};
