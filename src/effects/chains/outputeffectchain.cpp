#include "effects/chains/outputeffectchain.h"

#include "control/controlpushbutton.h"
#include "effects/effectslot.h"
#include "effects/effectsmanager.h"
#include "moc_outputeffectchain.cpp"

OutputEffectChain::OutputEffectChain(EffectsManager* pEffectsManager,
        EffectsMessengerPointer pEffectsMessenger)
        : EffectChain(formatEffectChainGroup("[Master]"),
                  pEffectsManager,
                  pEffectsMessenger,
                  SignalProcessingStage::Postfader) {
    addEffectSlot("[OutputEffectRack_[Master]_Effect1]");
    m_effectSlots[0]->setEnabled(true);

    m_pControlReset = std::make_unique<ControlPushButton>(
            ConfigKey("[OutputEffectRack_[Master]_Effect1]", "reset"));
    connect(m_pControlReset.get(),
            &ControlObject::valueChanged,
            this,
            [this](double value) {
                if (value > 0 && !m_effectSlots.isEmpty() && m_effectSlots[0]->isLoaded()) {
                    m_effectSlots[0]->loadEffectWithDefaults(m_effectSlots[0]->getManifest());
                }
            });

    // Register the main channel
    const ChannelHandleAndGroup* mainHandleAndGroup = nullptr;

    // TODO(Be): Remove this hideous hack to get the ChannelHandleAndGroup
    const QSet<ChannelHandleAndGroup>& registeredChannels =
            m_pEffectsManager->registeredInputChannels();
    for (const ChannelHandleAndGroup& handle_group : registeredChannels) {
        if (handle_group.name() == "[MasterOutput]") {
            mainHandleAndGroup = &handle_group;
            break;
        }
    }
    DEBUG_ASSERT(mainHandleAndGroup != nullptr);

    registerInputChannel(*mainHandleAndGroup);
    enableForInputChannel(*mainHandleAndGroup);
    m_pControlChainMix->set(1.0);
    sendParameterUpdate();
}

OutputEffectChain::~OutputEffectChain() = default;

QString OutputEffectChain::formatEffectChainGroup(
        const QString& group) {
    return QString("[OutputEffectRack_%1]").arg(group);
}
