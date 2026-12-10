#pragma once

#include <JuceHeader.h>
#include "PluginProcessor.h"

class VstAiDemoAudioProcessorEditor final : public juce::AudioProcessorEditor
{
public:
    explicit VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor&);
    ~VstAiDemoAudioProcessorEditor() override = default;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    VstAiDemoAudioProcessor& processorRef;

    // Sliders
    juce::Slider roomSizeSlider;
    juce::Slider decaySlider;
    juce::Slider preDelaySlider;
    juce::Slider dampingSlider;
    juce::Slider mixSlider;

    // Labels for sliders
    juce::Label roomSizeLabel;
    juce::Label decayLabel;
    juce::Label preDelayLabel;
    juce::Label dampingLabel;
    juce::Label mixLabel;

    // Attachments (must be declared after apvts and sliders)
    using SliderAttachment = juce::AudioProcessorValueTreeState::SliderAttachment;
    std::unique_ptr<SliderAttachment> roomSizeAttachment;
    std::unique_ptr<SliderAttachment> decayAttachment;
    std::unique_ptr<SliderAttachment> preDelayAttachment;
    std::unique_ptr<SliderAttachment> dampingAttachment;
    std::unique_ptr<SliderAttachment> mixAttachment;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(VstAiDemoAudioProcessorEditor)
};
