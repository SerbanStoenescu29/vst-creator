#pragma once

#include <JuceHeader.h>
#include "PluginProcessor.h"

class SpaceEchoAudioProcessorEditor final : public juce::AudioProcessorEditor
{
public:
    explicit SpaceEchoAudioProcessorEditor(SpaceEchoAudioProcessor&);
    ~SpaceEchoAudioProcessorEditor() override = default;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    SpaceEchoAudioProcessor& processor;

    juce::Slider roomSizeSlider;
    juce::Slider dampingSlider;
    juce::Slider mixSlider;

    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> roomSizeAttachment;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> dampingAttachment;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> mixAttachment;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(SpaceEchoAudioProcessorEditor)
};
